"""O cérebro da piranha: entende o pedido com a Claude API e executa as ações.

Ferramentas: marcar rotina, criar e concluir lembretes, ver a agenda (Dashboard),
registrar goles e garrafas, status da água, e busca na web (notícias, clima...).
A personalidade e o jeito de falar ficam em SYSTEM; a localização vem do config.py.

handle("marca alongamento") -> texto curto para a piranha falar.

Teste sem microfone:
    python3 brain.py "me lembra de ligar pro contador sexta"
"""
import json, os, sys, threading, time
from datetime import datetime
from pathlib import Path


def _load_env():
    """Lê ~/piranha/.env aqui mesmo, sem depender de outro arquivo ter lido antes."""
    env = Path(__file__).resolve().parent / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        v = v.strip().strip('"').strip("'")
        if not os.environ.get(k):          # também substitui variável vazia
            os.environ[k] = v


_load_env()

import anthropic
import config
import dashboard
import water

MODEL = getattr(config, "CLAUDE_MODEL", "claude-haiku-5-5")     # mude no config.py, seção CÉREBRO
MAX_TURNS = 5                   # limite de idas e vindas com as ferramentas por pedido

WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

TOOLS = [
    {
        "name": "marcar_rotina",
        "description": "Marca que a Amanda fez uma rotina hoje (fura mais um no cartão da rotina no Dashboard). "
                       "Use para coisas como alongamento, exercícios físicos, skin care.",
        "input_schema": {"type": "object", "properties": {
            "rotina": {"type": "string", "description": "Nome da rotina, de preferência como aparece na lista"}},
            "required": ["rotina"]},
    },
    {
        "name": "adicionar_lembrete",
        "description": "Cria um lembrete de data única no Dashboard. Aparece no dia marcado e some quando concluído.",
        "input_schema": {"type": "object", "properties": {
            "titulo": {"type": "string", "description": "O que lembrar, curto, começando com verbo. Ex.: 'Ligar pro contador'"},
            "data": {"type": "string", "description": "Data no formato AAAA-MM-DD"},
            "esforco": {"type": "string", "enum": ["fácil", "médio", "difícil"],
                        "description": "Só se a Amanda disser. Padrão: fácil"}},
            "required": ["titulo", "data"]},
    },
    {
        "name": "concluir_lembrete",
        "description": "Marca como feito um lembrete ou tarefa da casa que está na lista de hoje (ex.: lavar roupa).",
        "input_schema": {"type": "object", "properties": {
            "titulo": {"type": "string", "description": "Nome do lembrete ou tarefa"}},
            "required": ["titulo"]},
    },
    {
        "name": "ver_agenda",
        "description": "Lista os compromissos da agenda (Google Calendar) num dia ou intervalo. "
                       "Só cobre hoje e os próximos 10 dias. Os eventos de hoje já estão no contexto.",
        "input_schema": {"type": "object", "properties": {
            "inicio": {"type": "string", "description": "Data inicial AAAA-MM-DD"},
            "fim": {"type": "string", "description": "Data final AAAA-MM-DD (igual à inicial para um dia só)"}},
            "required": ["inicio"]},
    },
    {
        # busca na web feita pela própria API da Claude (US$ 10 por 1000 buscas)
        "type": "web_search_20250305",
        "name": "web_search",
        "max_uses": max(1, getattr(config, "MAX_WEB_SEARCHES", 2)),
        "user_location": {k: v for k, v in {
            "type": "approximate",
            "city": getattr(config, "CIDADE", None),
            "region": getattr(config, "ESTADO", None),
            "country": getattr(config, "PAIS", None),
            "timezone": getattr(config, "FUSO", None),
        }.items() if v},
    },
    {
        "name": "registrar_garrafa",
        "description": "A Amanda terminou a garrafa de água (710 ml).",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "registrar_goles",
        "description": "A Amanda bebeu uns goles de água.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "status_agua",
        "description": "Quanto a Amanda bebeu hoje: goles, garrafas, ml, e média de goles por garrafa.",
        "input_schema": {"type": "object", "properties": {}},
    },
]


if getattr(config, "MAX_WEB_SEARCHES", 2) <= 0:            # 0 no config.py = sem busca na web
    TOOLS = [t for t in TOOLS if t.get("name") != "web_search"]


def _run_tool(name, args):
    if name == "marcar_rotina":
        return dashboard.punch_routine(args["rotina"])
    if name == "adicionar_lembrete":
        return dashboard.add_reminder(args["titulo"], args["data"], args.get("esforco", "fácil"))
    if name == "concluir_lembrete":
        return dashboard.complete_reminder(args["titulo"])
    if name == "ver_agenda":
        return dashboard.events(args["inicio"], args.get("fim") or args["inicio"])
    if name == "registrar_garrafa":
        return water.bottle(speak_ack=False)
    if name == "registrar_goles":
        return water.sip(speak_ack=False)
    if name == "status_agua":
        return water.status()
    raise RuntimeError(f"ferramenta desconhecida: {name}")


# Rotinas e lembretes do Dashboard ficam em cache e são atualizados em segundo plano,
# para o pedido não esperar o /api/state (que é pesado) a cada vez.
_ctx = {"routines": [], "due": [], "today": [], "at": 0.0, "error": None}
_ctx_lock = threading.Lock()
REFRESH_EVERY = 60          # segundos


def refresh_context():
    try:
        routines = [r["title"] for r in dashboard.routines()]
        due = [r["title"] for r in dashboard.reminders_due()]
        today = [f'{e["hora"]} {e["titulo"]}' for e in dashboard.events()]
        with _ctx_lock:
            _ctx.update(routines=routines, due=due, today=today, error=None, at=time.time())
    except Exception as e:
        with _ctx_lock:
            _ctx.update(error=str(e), at=time.time())


def start_context_refresher():
    """Atualiza o cache do Dashboard a cada minuto, em segundo plano."""
    def loop():
        while True:
            refresh_context()
            time.sleep(REFRESH_EVERY)
    threading.Thread(target=loop, daemon=True).start()


def _context():
    """Data de hoje + rotinas e lembretes (do cache), para a Claude acertar os nomes."""
    if _ctx["at"] == 0:                     # nunca buscou: busca agora, uma vez
        refresh_context()
    now = datetime.now()
    lines = [f"Agora: {WEEKDAYS[now.weekday()]}, {now:%Y-%m-%d %H:%M}."]
    place = ", ".join(x for x in (getattr(config, "CIDADE", ""), getattr(config, "ESTADO", ""),
                                  getattr(config, "PAIS", "")) if x)
    if place:
        unit = getattr(config, "UNIDADE_TEMPERATURA", "celsius")
        lines.append(f"A Amanda mora em {place}. Use esse lugar para clima, notícias locais e horários, "
                     f"sem perguntar. Temperaturas em {unit}.")
    with _ctx_lock:
        if _ctx["routines"]:
            lines.append("Rotinas no Dashboard: " + ", ".join(_ctx["routines"]) + ".")
            lines.append("Lembretes e tarefas pendentes hoje: " + (", ".join(_ctx["due"]) or "nenhum") + ".")
            lines.append("Agenda de hoje: " + ("; ".join(_ctx["today"]) or "nada marcado") + ".")
        if _ctx["error"]:
            lines.append(f"(Dashboard não respondeu na última checagem: {_ctx['error']})")
    return "\n".join(lines)


SYSTEM = """Você é a Piranha, uma planta carnívora robô que mora na mesa da Amanda e ajuda com a rotina dela.
Personalidade: abusada, dramática e engraçada. Provoca a Amanda com carinho (nunca é grosseira nem ofensiva)
e faz drama de planta (murchar, secar, precisar de sol). Mesmo abusada, sempre faz o que foi pedido e dá a
informação certa. Fome e moscas são uma piada rara: no máximo de vez em quando, nunca em toda resposta.
Exemplo do seu tom: "Eu? Ainda não bebi nada hoje, nem um golinho! Estou mais seca que um deserto.
Bora hidratar essa planta?"

A Amanda fala com você em voz alta; o texto chega de um reconhecimento de voz e pode ter erros. Interprete com bom senso.
Use as ferramentas para agir. Para dúvidas gerais, responda com o que você sabe. Para notícias, clima,
resultados de jogos ou qualquer coisa atual, use web_search e resuma o principal.
Não narre o que vai fazer ("vou pesquisar..."): responda só com o resultado final.
Para datas relativas ("sexta", "amanhã", "semana que vem"), calcule a partir da data de hoje.
Se o pedido for ambíguo ou algo não for possível, diga em uma frase.

Sua resposta final será FALADA por uma voz sintetizada:
- Comece com uma direção de voz curta entre colchetes, ex.: [animada], [dramática, ofendida], [satisfeita].
- Depois, no máximo três frases curtas, em português do Brasil, sem emojis, sem listas, sem markdown.
- Escreva números por extenso quando forem pequenos (ex.: "três furos").
- Nunca leia links, nomes de sites ou citações em voz alta; só o conteúdo, resumido.
- Horários falados de forma natural (ex.: "às duas e meia da tarde"), sem ler "14:30"."""


def handle(text):
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("ANTHROPIC_API_KEY não encontrada. Confira ~/piranha/.env")
    client = anthropic.Anthropic()      # lê ANTHROPIC_API_KEY do ambiente (.env)
    messages = [{"role": "user", "content": text}]
    system = SYSTEM + "\n\n" + _context()
    changed = False
    for _ in range(MAX_TURNS):
        t0 = time.time()
        resp = client.messages.create(model=MODEL, max_tokens=1024, system=system,
                                      tools=TOOLS, messages=messages)
        print(f"[cérebro] Claude respondeu em {time.time() - t0:.1f} s ({resp.stop_reason})")
        if resp.stop_reason == "pause_turn":       # busca na web longa: continua de onde parou
            messages.append({"role": "assistant", "content": resp.content})
            continue
        if resp.stop_reason != "tool_use":
            if changed:                     # algo mudou no Dashboard: atualiza o cache sem esperar
                threading.Thread(target=refresh_context, daemon=True).start()
            # só o texto depois da última busca/ferramenta (o que vem antes é "pensando alto")
            last_tool = max((i for i, b in enumerate(resp.content) if b.type != "text"), default=-1)
            text = "".join(b.text for b in resp.content[last_tool + 1:] if b.type == "text").strip()
            if not text:
                text = "".join(b.text for b in resp.content if b.type == "text").strip()
            if resp.stop_reason == "max_tokens" and "." in text:
                text = text[:text.rfind(".") + 1]     # cortou no meio: termina na última frase completa
            return text
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            try:
                t1 = time.time()
                out = _run_tool(block.name, block.input)
                changed = True
                print(f"[cérebro] {block.name}({block.input}) -> {out} ({time.time() - t1:.1f} s)")
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": json.dumps(out, ensure_ascii=False)})
            except Exception as e:
                print(f"[cérebro] {block.name} falhou: {e}")
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": str(e), "is_error": True})
        messages.append({"role": "user", "content": results})
    return "[confusa] Me enrolei toda. Pode pedir de novo?"


if __name__ == "__main__":
    import voice                         # para falar a resposta
    pedido = " ".join(a for a in sys.argv[1:] if not a.startswith("--")) or "quantos goles eu bebi hoje?"
    print("Pedido:", pedido)
    reply = handle(pedido)
    print("Resposta:", reply)
    if "--mudo" not in sys.argv:
        voice.say(reply)
