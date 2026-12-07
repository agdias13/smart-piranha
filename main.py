"""Liga a piranha inteira: água, rastreamento do rosto, ouvido ("piranha, ...") e lembretes falados.

Rode a partir da pasta do projeto:  cd ~/piranha && source .venv/bin/activate && python3 main.py

Lembretes falados ficam em reminders.json. Dois tipos:
  horário fixo:    {"time": "11:45", "days": ["monday", ...], "say": "Hora do almoço!"}
  com frequência:  {"every_min": 60, "from": "09:00", "to": "17:00", "days": [...], "say": "Alonga!"}
"say" pode ser uma frase ou uma lista de frases (ela sorteia uma a cada vez).
"days" é opcional: sem ele, vale de segunda a sexta.
"""
import json, random, threading, time
from datetime import datetime
from pathlib import Path
import schedule
import listen
import tracker
import water
from talk import speak
from voice import GREETING

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAYS = DAYS[:5]


def _say_one(say):
    """Fala a frase, ou sorteia uma se for uma lista."""
    text = random.choice(say) if isinstance(say, list) else say
    threading.Thread(target=speak, args=(text,)).start()


def _every(r):
    """Lembrete com frequência: só fala nos dias e no horário escolhidos."""
    days = [DAYS.index(d) for d in r.get("days", WEEKDAYS)]
    start, end = r.get("from", "09:00"), r.get("to", "17:00")

    def job():
        now = datetime.now()
        if now.weekday() in days and start <= now.strftime("%H:%M") < end:
            print(f"[lembrete] {r.get('name', 'a cada ' + str(r['every_min']) + ' min')}")
            _say_one(r["say"])
    schedule.every(r["every_min"]).minutes.do(job)


def load_reminders():
    path = Path("reminders.json")
    if not path.exists():
        print("[main] sem reminders.json, pulando os lembretes falados")
        return
    for r in json.loads(path.read_text()):
        if "every_min" in r:
            _every(r)
        else:
            for day in r.get("days", WEEKDAYS):
                getattr(schedule.every(), day).at(r["time"]).do(_say_one, r["say"])
    print(f"[main] {len(schedule.get_jobs())} lembretes agendados")


water.start()                                                                    # lembretes de água + garrafinha do desktop (porta 8090)
threading.Thread(target=tracker.run, daemon=True).start()
threading.Thread(target=listen.run, daemon=True).start()                        # "piranha, ..."
load_reminders()
speak(GREETING)

while True:
    schedule.run_pending()
    time.sleep(1)
