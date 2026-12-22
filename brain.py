"""O cérebro da piranha: entende o pedido com a Claude API e executa as ações.

Ferramentas: marcar rotina, criar e concluir lembretes e tarefas, ver a agenda (Kinvila),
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

GIVE_UP = "[dando de ombros] Não entendi. Deixa pra lá, então."

WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

TOOLS = [
    {
        "name": "perguntar",
        "description": "Faz uma pergunta em voz alta para a Amanda e escuta a resposta. Use sempre que faltar uma "
                       "informação para fazer o que ela pediu (qual rotina, que dia, tarefa ou lembrete). "
                       "Uma pergunta por vez. Não use para provocações nem para puxar conversa.",
        "input_schema": {"type": "object", "properties": {
            "pergunta": {"type": "string",
                         "description": "A fala completa, curta: direção de voz entre colchetes e a pergunta. "
                                        "Ex.: '[curiosa] Pra que dia é esse lembrete?'"}},
            "required": ["pergunta"]},
    },
    {
        "name": "marcar_rotina",
        "description": "Marca que a Amanda fez uma rotina hoje (fura mais um no cartão da rotina no Kinvila). "
                       "Use para coisas como alongamento, exercícios físicos, skin care. "
                       "Se mais de uma rotina combinar com o que ela falou, não escolha: pergunte qual.",
        "input_schema": {"type": "object", "properties": {
            "rotina": {"type": "string", "description": "Nome da rotina, de preferência como aparece na lista"}},
            "required": ["rotina"]},
    },
    {
        "name": "adicionar_lembrete",
        "description": "Cria um lembrete de data única no Kinvila. Aparece no dia marcado e some quando concluído. "
                       "Use quando ela pedir para ser lembrada ou disser um dia. Para tarefa sem data, use adicionar_tarefa.",
        "input_schema": {"type": "object", "properties": {
            "titulo": {"type": "string", "description": "O que lembrar, curto, começando com verbo. Ex.: 'Ligar pro contador'"},
            "data": {"type": "string", "description": "Data no formato AAAA-MM-DD"},
            "esforco": {"type": "string", "enum": ["fácil", "médio", "difícil"],
                        "description": "Só se a Amanda disser. Padrão: fácil"},
            "pessoa": {"type": "string",
                       "description": "Nome da pessoa, só se o lembrete for para outra pessoa (ex.: 'pro Kevin'). "
                                      "Se for da própria Amanda, não mande"}},
            "required": ["titulo", "data"]},
    },
    {
        "name": "adicionar_tarefa",
        "description": "Cria uma tarefa no Kinvila. Tarefa não tem data e fica na lista até ser feita. "
                       "Use quando ela pedir para adicionar ou criar uma tarefa. Se não der para saber se ela quer "
                       "tarefa ou lembrete, não crie nada: pergunte.",
        "input_schema": {"type": "object", "properties": {
            "titulo": {"type": "string", "description": "O que fazer, curto, começando com verbo. Ex.: 'Limpar a garagem'"},
            "pessoa": {"type": "string",
                       "description": "Nome da pessoa, só se a tarefa for para outra pessoa (ex.: 'pro Kevin'). "
                                      "Se for da própria Amanda, não mande"},
            "para_todos": {"type": "boolean",
                           "description": "true só se ela disser que é de todos, da família ou da casa toda"}},
            "required": ["titulo"]},
    },
    {
        "name": "concluir_lembrete",
        "description": "Marca como feito um lembrete de hoje ou uma tarefa pendente (ex.: lavar roupa). "
                       "Se mais de um combinar com o que ela falou, não escolha: pergunte qual.",
        "input_schema": {"type": "object", "properties": {
            "titulo": {"type": "string", "description": "Nome do lembrete ou tarefa"}},
            "required": ["titulo"]},
    },
    {
        "name": "ver_agenda",
        "description": "Lista os compromissos da agenda num dia ou intervalo. Só cobre 14 dias, contando hoje. "
                       "Os eventos de hoje já estão no contexto.",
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
        return dashboard.add_reminder(args["titulo"], args["data"], args.get("esforco", "fácil"),
                                      args.get("pessoa"))
    if name == "adicionar_tarefa":
        return dashboard.add_todo(args["titulo"], args.get("pessoa"), args.get("para_todos", False))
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


# Rotinas e lembretes do Kinvila ficam em cache e são atualizados em segundo plano,
# para o pedido não esperar a rede a cada vez.
_ctx = {"routines": [], "due": [], "todos": [], "today": [], "at": 0.0, "error": None}
_ctx_lock = threading.Lock()
REFRESH_EVERY = 60          # segundos


def refresh_context():
    try:
        data = dashboard.day()
        routines = list(dict.fromkeys(r["text"] for r in dashboard.my_routines(data)))   # sem nomes repetidos
        due = [r["text"] for r in data.get("reminders", [])]
        todos = [t["text"] for t in dashboard.pending_todos(data)]
        today = [f'{e["hora"]} {e["titulo"]}'.strip() for e in dashboard.events_from(data)]
        with _ctx_lock:
            _ctx.update(routines=routines, due=due, todos=todos, today=today, error=None, at=time.time())
    except Exception as e:
        with _ctx_lock:
            _ctx.update(error=str(e), at=time.time())


def start_context_refresher():
    """Atualiza o cache do Kinvila a cada minuto, em segundo plano."""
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
            lines.append("Rotinas no Kinvila: " + ", ".join(_ctx["routines"]) + ".")
            lines.append("Lembretes pendentes hoje: " + (", ".join(_ctx["due"]) or "nenhum") + ".")
            lines.append("Tarefas pendentes: " + ("; ".join(_ctx["todos"]) or "nenhuma") + ".")
            lines.append("Agenda de hoje: " + ("; ".join(_ctx["today"]) or "nada marcado") + ".")
        if _ctx["error"]:
            lines.append(f"(Kinvila não respondeu na última checagem: {_ctx['error']})")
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
Lembrete tem dia ("me lembra de... sexta"); tarefa não tem data e fica na lista até ser feita ("adiciona a tarefa...").
Se ela pedir para anotar ou adicionar algo sem deixar claro qual dos dois, não crie nada e pergunte: tarefa ou lembrete?
Se pedir uma tarefa com dia marcado, também pergunte, porque tarefa não guarda data.
Lembrete sem dia: pergunte para quando é, não escolha hoje por conta própria.
Sempre que você precisar de uma resposta dela para continuar, use a ferramenta perguntar: é a única forma de ouvir a
resposta. Nunca faça esse tipo de pergunta no texto final. Provocações que não esperam resposta podem ir no texto.
Se a resposta dela for uma desistência, não faça nada e diga só algo curto. Se for um pedido novo, atenda o novo.

Sua resposta final será FALADA por uma voz sintetizada:
- Comece com uma direção de voz curta entre colchetes, ex.: [animada], [dramática, ofendida], [satisfeita].
- Depois, no máximo três frases curtas, em português do Brasil, sem emojis, sem listas, sem markdown.
- Escreva números por extenso quando forem pequenos (ex.: "três furos").
- Nunca leia links, nomes de sites ou citações em voz alta; só o conteúdo, resumido.
- Horários falados de forma natural (ex.: "às duas e meia da tarde"), sem ler "14:30"."""


def handle(text):
    """Um pedido só, sem continuar a conversa: devolve o que falar."""
    return converse(text)[0]


def converse(text, pending=None, can_ask=True):
    """Atende um pedido, ou a resposta a uma pergunta (pending = o que a chamada anterior devolveu).

    Devolve (fala, pending). pending só vem preenchido quando a fala é uma pergunta que espera resposta.
    can_ask=False: se ela ainda quiser perguntar, desiste.
    """
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("ANTHROPIC_API_KEY não encontrada. Confira ~/piranha/.env")
    client = anthropic.Anthropic()      # lê ANTHROPIC_API_KEY do ambiente (.env)
    if pending:                         # continua o pedido: a resposta dela é o resultado da ferramenta perguntar
        answer = {"type": "tool_result", "tool_use_id": pending["ask_id"], "content": f"Ela respondeu: {text}"}
        messages = pending["messages"] + [{"role": "user", "content": pending["results"] + [answer]}]
    else:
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
            if changed:                     # algo mudou no Kinvila: atualiza o cache sem esperar
                threading.Thread(target=refresh_context, daemon=True).start()
            # só o texto depois da última busca/ferramenta (o que vem antes é "pensando alto")
            last_tool = max((i for i, b in enumerate(resp.content) if b.type != "text"), default=-1)
            text = "".join(b.text for b in resp.content[last_tool + 1:] if b.type == "text").strip()
            if not text:
                text = "".join(b.text for b in resp.content if b.type == "text").strip()
            if resp.stop_reason == "max_tokens" and "." in text:
                text = text[:text.rfind(".") + 1]     # cortou no meio: termina na última frase completa
            return text, None
        messages.append({"role": "assistant", "content": resp.content})
        results, ask = [], None
        for block in resp.content:
            if block.type != "tool_use":
                continue
            if block.name == "perguntar" and ask is None:
                ask = block                 # o resultado vem depois, quando ela responder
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
        if ask:
            if changed:
                threading.Thread(target=refresh_context, daemon=True).start()
            question = str(ask.input.get("pergunta", "")).strip()
            if not can_ask or not question:
                return GIVE_UP, None
            return question, {"messages": messages, "results": results, "ask_id": ask.id}
        messages.append({"role": "user", "content": results})
    return "[confusa] Me enrolei toda. Pede de novo, vai.", None


if __name__ == "__main__":
    import voice                         # para falar a resposta
    pedido = " ".join(a for a in sys.argv[1:] if not a.startswith("--")) or "quantos goles eu bebi hoje?"
    print("Pedido:", pedido)
    reply = handle(pedido)
    print("Resposta:", reply)
    if "--mudo" not in sys.argv:
        voice.say(reply)
