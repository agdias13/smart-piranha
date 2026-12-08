"""Boca compartilhada: garante que só uma coisa fala por vez (água, lembretes, respostas).

Em reunião (botão de reunião do PC), ela não fala. Os lembretes que dispararem nesse
tempo ficam guardados e são anunciados quando a reunião acaba. Confirmações rápidas
(speak com wait=False, como o "Glub glub!" de um gole) são só descartadas.
"""
import threading
import meeting
from voice import say

busy = threading.Lock()   # só uma fala por vez (o ouvido também usa isso para ignorar o microfone)
listening = threading.Event()   # ligado enquanto o ouvido grava um pedido: a cabeça fica parada (servo faz barulho)
awake = threading.Event()       # desligado = dormindo: a câmera não procura rosto até ouvir "piranha"
awake.set()

AFTER_MEETING = "[aliviada] Acabou a reunião? Enquanto você estava ocupada:"
_missed = []              # lembretes guardados durante a reunião
_missed_lock = threading.Lock()


def speak(text, wait=True):
    """Fala o texto. wait=False: se ela já estiver falando, desiste em vez de esperar.
    Em reunião, guarda o texto para depois (ou descarta, se wait=False)."""
    if meeting.active():
        if wait:
            with _missed_lock:
                if text not in _missed:      # o mesmo lembrete duas vezes vira um só
                    _missed.append(text)
            print(f"[reunião] guardado para depois: {text}")
        else:
            print(f"[reunião] calada: {text}")
        return False
    if not busy.acquire(blocking=wait):
        return False
    try:
        say(text)
    finally:
        busy.release()
    return True


def speak_async(text, wait=True):
    threading.Thread(target=speak, args=(text, wait), daemon=True).start()


def _announce_missed():
    """Chamado quando a reunião acaba: fala os lembretes guardados."""
    with _missed_lock:
        missed = list(_missed)
        _missed.clear()
    if not missed:
        return
    speak(AFTER_MEETING)
    for text in missed:
        speak(text)


meeting.on_end(_announce_missed)
