"""Fala com o Kinvila, o dashboard da família.

A chave vem do .env:  KINVILA_DEVICE_KEY=...  (nunca escreva a chave aqui nem no log)
Os ids de rotinas, lembretes e tarefas vêm do /day; aqui eles são achados pelo nome.
"""
import json, os, unicodedata, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timedelta

BASE_URL = "https://oeuqvstqgiohviuhhufk.supabase.co/functions/v1/api/home/device"
TIMEOUT = 10
MAX_EVENT_DAYS = 14         # limite do Kinvila, contando hoje
EFFORTS = {"facil": "easy", "medio": "medium", "dificil": "hard"}


def _request(path, payload=None):
    key = os.environ.get("KINVILA_DEVICE_KEY")
    if not key:
        raise RuntimeError("KINVILA_DEVICE_KEY não encontrada. Confira ~/piranha/.env")
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE_URL + path, data=data, method="POST" if data else "GET",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise RuntimeError(f"Kinvila respondeu {e.code}: {detail}")
    except OSError as e:                    # sem rede, DNS, tempo esgotado
        raise RuntimeError(f"Kinvila não respondeu: {e}")


def _norm(text):
    """minúsculas e sem acento, para 'exercicios' achar 'Exercícios físicos'."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return text.lower().strip()


def _best_match(name, options):
    """Acha o título mais parecido (exato, depois 'contém')."""
    n = _norm(name)
    for o in options:
        if _norm(o) == n:
            return o
    for o in options:
        if n in _norm(o) or _norm(o) in n:
            return o
    return None


def day():
    """O dia de hoje: members, reminders, routines, events..."""
    return _request("/day")


def _member_id(name):
    """Acha o id da pessoa pelo nome."""
    members = day().get("members", [])
    match = _best_match(name, [m["name"] for m in members])
    if not match:
        raise RuntimeError(f"pessoa '{name}' não encontrada. Pessoas: {', '.join(m['name'] for m in members)}")
    return next(m["id"] for m in members if m["name"] == match)


def add_reminder(title, due, effort="fácil", member=None):
    """Cria um lembrete avulso para a data (AAAA-MM-DD). Sem member, é da pessoa dona da chave."""
    payload = {"text": title, "dueOn": due, "effort": EFFORTS.get(_norm(effort), "easy")}
    if member and member.strip():
        payload["memberId"] = _member_id(member)
    _request("/reminders", payload)
    out = {"lembrete": title, "data": due}
    if "memberId" in payload:
        out["pessoa"] = member
    return out


def add_todo(title, member=None, everyone=False):
    """Cria uma tarefa (sem data, fica até ser feita). Sem member nem everyone, é da pessoa dona da chave."""
    if not title.strip():
        raise RuntimeError("faltou dizer qual é a tarefa")
    payload = {"text": title.strip()}
    out = {"tarefa": payload["text"]}
    if everyone:
        payload["forEveryone"] = True
        out["pessoa"] = "todos"
    elif member and member.strip():
        payload["memberId"] = _member_id(member)
        out["pessoa"] = member
    _request("/todos", payload)
    return out


def _find(name, items, what):
    """Acha pelo nome um item com 'text'. Se houver mais de um parecido, dá erro pedindo para perguntar qual."""
    n = _norm(name)
    if not n:
        raise RuntimeError(f"faltou dizer o nome ({what})")
    found = [i for i in items if _norm(i["text"]) == n]
    if not found:
        found = [i for i in items if n in _norm(i["text"]) or _norm(i["text"]) in n]
    if not found:
        raise RuntimeError(f"{what} '{name}' não encontrado(a). Opções: {', '.join(i['text'] for i in items) or 'nenhuma'}")
    if len(found) > 1:
        raise RuntimeError(f"nada foi marcado: há mais de um(a) {what} parecido(a) com '{name}': "
                           f"{'; '.join(i['text'] for i in found)}. Pergunte qual é")
    return found[0]


def my_routines(data):
    """Rotinas da pessoa dona da chave (e as sem dono). As dos outros ficam de fora."""
    return [r for r in data.get("routines", []) if r.get("memberId") in (None, data.get("you"))]


def pending_todos(data):
    return [t for t in data.get("todos", []) if not t.get("done")]


def _post_id(kind, item_id, action):
    return _request(f"/{kind}/{urllib.parse.quote(item_id, safe='')}/{action}", {})


def punch_routine(title):
    """Fura a rotina hoje."""
    r = _find(title, my_routines(day()), "rotina")
    total = r["punchesToComplete"]
    if r.get("punchedToday"):
        return {"rotina": r["text"], "ja_estava_marcada_hoje": True, "furos": r["punches"],
                "furos_que_faltam": total - r["punches"]}
    _post_id("routines", r["id"], "punch")
    punches = r["punches"] + 1
    completed = punches >= total
    return {"rotina": r["text"], "furos": 0 if completed else punches,
            "furos_que_faltam": 0 if completed else total - punches, "cartao_completo": completed}


def complete_reminder(title):
    """Conclui um lembrete de hoje ou uma tarefa pendente. Os da dona da chave (e os de todos) vêm primeiro."""
    data = day()
    items = ([{**r, "rota": ("reminders", "complete")} for r in data.get("reminders", [])] +
             [{**t, "rota": ("todos", "done")} for t in pending_todos(data)])
    mine = [i for i in items if i.get("memberId") in (None, data.get("you"))]
    n = _norm(title)
    has_mine = any(n in _norm(i["text"]) or _norm(i["text"]) in n for i in mine)
    item = _find(title, mine if has_mine else items, "lembrete ou tarefa")
    kind, action = item["rota"]
    _post_id(kind, item["id"], action)
    return {"concluido": item["text"]}


def _event(e):
    """Dia, hora local e título de um evento."""
    start = str(e.get("start") or "")
    if e.get("allDay"):
        hour = "dia todo"
    elif "T" in start:                      # data e hora completas: passa para o horário daqui
        t = datetime.fromisoformat(start.replace("Z", "+00:00"))
        hour = f"{t.astimezone() if t.tzinfo else t:%H:%M}"
    else:
        hour = start
    return {"dia": e.get("day"), "hora": hour, "titulo": e.get("title", "compromisso")}


def events_from(data):
    return [_event(e) for e in data.get("events", [])]


def events(start=None, end=None):
    """Eventos da agenda entre start e end (AAAA-MM-DD, inclusivo). O Kinvila só mostra 14 dias, contando hoje."""
    today = date.today()
    first = date.fromisoformat(start) if start else today
    last = date.fromisoformat(end) if end else first
    limit = today + timedelta(days=MAX_EVENT_DAYS - 1)
    if last < first:
        raise RuntimeError("a data final é antes da inicial")
    if first < today or last > limit:
        raise RuntimeError(f"só dá para ver a agenda de {today} até {limit}")
    data = _request(f"/events?days={(last - today).days + 1}")
    if data.get("failed"):                  # alguma agenda não carregou: não deixa parecer que o dia está livre
        print(f"[kinvila] {len(data['failed'])} agenda(s) não carregaram")
    out = {"eventos": [e for e in events_from(data) if first.isoformat() <= e["dia"] <= last.isoformat()]}
    if data.get("failed"):
        out["aviso"] = "alguma agenda não carregou; pode faltar compromisso"
    return out
