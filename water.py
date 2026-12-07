"""Lembrete de água da piranha.

- Lembra a cada 20 min, de segunda a sexta, das 9h às 17h (tudo ajustável no config.py).
- O mesmo servidor também recebe o modo reunião (POST /meeting) do botão de reunião do PC.
- Recebe "tomei uns goles" e "acabei a garrafa" pela rede (porta 8090), vindos da
  garrafinha do desktop (water_button.pyw), e pela voz ("piranha, acabei a garrafa").
- Anota goles, garrafas e lembretes em water_log.jsonl, e calcula quantos
  goles (e lembretes) cada garrafa costuma levar.
"""
import json, random, sys, threading, time
from datetime import datetime, date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import config
import meeting
from talk import speak, speak_async

# Ajustes (mude no config.py, seção ÁGUA)
PORT = getattr(config, "WATER_PORT", 8090)
INTERVAL_MIN = getattr(config, "WATER_INTERVAL_MIN", 20)
WORK_START = getattr(config, "WORK_START", 9)
WORK_END = getattr(config, "WORK_END", 17)
WORK_DAYS = getattr(config, "WORK_DAYS", [0, 1, 2, 3, 4])
BOTTLE_ML = getattr(config, "BOTTLE_ML", 710)
GUESS_SIPS = getattr(config, "GUESS_SIPS", 8)
AVERAGE_OVER = getattr(config, "AVERAGE_OVER", 5)
LOG = Path("water_log.jsonl")

REMINDERS = [
    "[abusada, provocando] Amanda! Vinte minutos sem água? Até eu, que sou planta, tô com sede.",
    "[dramática] Estou murchando aqui... e você também! Bebe água!",
    "[mandona, mas fofa] Garrafa na mão. Agora. Eu tô vendo você.",
    "[sarcástica] Ah, claro, a água vai se beber sozinha. Vai lá, um golinho.",
    "[impaciente] Ei, sumiu a garrafa? Volta aqui e dá um gole.",
]
SIP_ACKS = [
    "[satisfeita] Isso! Glub glub.",
    "[orgulhosa] Olha ela, se hidratando!",
    "[abusada] Só isso? Tá bom, vou aceitar.",
    "[animada] Anotado! Planta feliz.",
]
BOTTLE_ACKS = [
    "[comemorando, exagerada] Garrafa inteira em {sips} goles! Eu choro! Já são {ml} mililitros hoje.",
    "[orgulhosa] Arrasou! {ml} mililitros hoje. Tô orgulhosa de você.",
    "[abusada] Garrafa vazia? Finalmente! Foram {sips} goles.",
]

_lock = threading.Lock()
_timer = time.monotonic()        # âncora do próximo lembrete
_interval_min = INTERVAL_MIN


def working_now():
    now = datetime.now()
    return now.weekday() in WORK_DAYS and WORK_START <= now.hour < WORK_END


def _log(kind, **extra):
    entry = {"t": datetime.now().isoformat(timespec="seconds"), "type": kind, **extra}
    with LOG.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def _entries():
    if not LOG.exists():
        return []
    return [json.loads(l) for l in LOG.read_text().splitlines() if l.strip()]


def stats():
    """Totais de hoje, a garrafa atual e a média de goles e lembretes por garrafa."""
    today = date.today().isoformat()
    sips_today = bottles_today = ml_today = 0
    sips_bottle = reminders_bottle = 0       # desde a última garrafa terminada
    done = []                                # garrafas terminadas: (goles, lembretes)
    for e in _entries():
        kind = e.get("type", "sip")
        is_today = e["t"].startswith(today)
        if kind == "sip":
            sips_bottle += 1
            sips_today += is_today
        elif kind == "reminder":
            reminders_bottle += 1
        elif kind == "bottle":
            done.append((sips_bottle, reminders_bottle))
            sips_bottle = reminders_bottle = 0
            if is_today:
                bottles_today += 1
                ml_today += e.get("ml", BOTTLE_ML)
    recent = [d for d in done if d[0] > 0][-AVERAGE_OVER:]
    est_sips = sum(d[0] for d in recent) / len(recent) if recent else GUESS_SIPS
    est_rem = sum(d[1] for d in recent) / len(recent) if recent else None
    return {
        "sips_today": sips_today, "bottles_today": bottles_today, "ml_today": ml_today,
        "sips_this_bottle": sips_bottle, "reminders_this_bottle": reminders_bottle,
        "est_sips_per_bottle": round(est_sips, 1),
        "est_reminders_per_bottle": round(est_rem, 1) if est_rem is not None else None,
        "bottles_measured": len(recent), "bottle_ml": BOTTLE_ML,
    }


def status():
    return {"working": working_now(), **stats()}


def _drank():
    global _timer
    with _lock:
        _timer = time.monotonic()


def sip(speak_ack=True):
    """Tomei uns goles: zera o contador e a piranha confirma."""
    _drank()
    _log("sip")
    print("[água] goles")
    if speak_ack:
        speak_async(random.choice(SIP_ACKS), wait=False)   # já falando? só anota, sem falar
    return status()


def bottle(ml=BOTTLE_ML, speak_ack=True):
    """Acabei a garrafa: anota os ml e comemora. speak_ack=False quando a Claude vai responder."""
    sips = stats()["sips_this_bottle"]
    _drank()
    _log("bottle", ml=ml)
    total = stats()["ml_today"]
    print(f"[água] garrafa em {sips} goles ({total} ml hoje)")
    if speak_ack:
        speak_async(random.choice(BOTTLE_ACKS).format(ml=total, sips=sips), wait=False)
    return {**status(), "goles_nesta_garrafa": sips}


class Handler(BaseHTTPRequestHandler):
    def _json(self, code, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/status":
            self._json(200, status())
        elif self.path == "/meeting":
            self._json(200, meeting.status())
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/meeting":                # botão de reunião do PC: {"on": true/false}
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            meeting.set_meeting(bool(body.get("on")))
            self._json(200, meeting.status())
        elif self.path == "/sip":
            self._json(200, sip())
        elif self.path == "/bottle":
            self._json(200, bottle())
        else:
            self._json(404, {"error": "not found"})

    def log_message(self, *args):   # sem log de cada pedido no terminal
        pass


def _reminder_loop(ignore_hours):
    global _timer
    while True:
        time.sleep(5)
        if meeting.active():
            continue                        # em reunião: segura o lembrete (vem logo depois que acabar)
        if not ignore_hours and not working_now():
            with _lock:
                _timer = time.monotonic()   # o primeiro lembrete vem às 9h20, não às 9h00
            continue
        with _lock:
            due = time.monotonic() - _timer >= _interval_min * 60
            if due:
                _timer = time.monotonic()
        if due:
            print("[água] lembrete")
            _log("reminder")
            speak(random.choice(REMINDERS))


def start(interval_min=INTERVAL_MIN, ignore_hours=False):
    global _interval_min
    _interval_min = interval_min
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=_reminder_loop, args=(ignore_hours,), daemon=True).start()


if __name__ == "__main__":
    test = "--test" in sys.argv
    start(interval_min=1 if test else INTERVAL_MIN, ignore_hours=test)
    print("Teste: lembrete a cada 1 minuto, a qualquer hora." if test else "Lembrete de água rodando.")
    print(f"Ouvindo na porta {PORT}: POST /sip, POST /bottle, GET /status. Ctrl+C para sair.")
    while True:
        time.sleep(1)
