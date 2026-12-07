"""Fala com o Family Dashboard (FastAPI).

O endereço vem do .env:  DASHBOARD_URL=http://IP-DO-PC:8080
Depois da migração para o Pi, vira  DASHBOARD_URL=http://localhost:8080
"""
import json, os, unicodedata, urllib.error, urllib.request

TIMEOUT = 5


def _url():
    return os.environ.get("DASHBOARD_URL", "http://localhost:8080").rstrip("/")


def _request(path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(_url() + path, data=data, method="POST" if data else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        try:
            detail = json.loads(detail).get("detail", detail)
        except Exception:
            pass
        raise RuntimeError(f"Dashboard respondeu {e.code}: {detail}")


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


def state():
    return _request("/api/state")


def routines():
    return state().get("routines", [])


def reminders_due():
    return _request("/api/reminders").get("reminders", [])


def punch_routine(title, member="Amanda"):
    """Fura mais um no cartão da rotina."""
    items = [r for r in routines() if r["member"] == member] or routines()
    match = _best_match(title, [r["title"] for r in items])
    if not match:
        raise RuntimeError(f"rotina '{title}' não encontrada. Rotinas: {', '.join(r['title'] for r in items)}")
    r = next(r for r in items if r["title"] == match)
    target = r["punches"] + 1
    res = _request("/api/routines/set", {"title": match, "member": r["member"],
                                         "target": target, "source": "piranha"})
    completed = target >= r["punches_to_complete"]
    return {"rotina": match, "furos": 0 if completed else target,
            "furos_para_completar": r["punches_to_complete"],
            "cartao_completo": completed, "estrelas": res.get("stars", 0)}


def complete_reminder(title):
    """Conclui um lembrete ou tarefa (chore ou avulso) que esteja na lista."""
    due = reminders_due()
    match = _best_match(title, [r["title"] for r in due]) or title
    member = next((r["member"] for r in due if r["title"] == match), "")
    res = _request("/api/reminders/complete", {"title": match, "member": member})
    return {"lembrete": match, "energia": res.get("energy")}


def add_reminder(title, date, effort="fácil", member="Amanda"):
    """Cria um lembrete avulso para a data (AAAA-MM-DD)."""
    res = _request("/api/reminders/add", {"title": title, "date": date,
                                           "effort": effort, "member": member})
    return {"lembrete": res["title"], "data": res["date"], "ja_existia": res.get("duplicate", False)}


def events(start=None, end=None):
    """Eventos da agenda (Google Calendar via Dashboard) entre start e end (AAAA-MM-DD, inclusivo).

    O Dashboard só conhece os próximos 10 dias.
    """
    from datetime import date
    start = start or date.today().isoformat()
    end = end or start
    upcoming = _request("/api/events").get("upcoming", [])
    return [{"dia": e["dia"], "hora": e["hora"], "titulo": e["titulo"], "agenda": e["calendar"]}
            for e in upcoming if start <= e["dia"] <= end]
