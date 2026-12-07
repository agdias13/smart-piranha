"""Modo reunião: enquanto estiver ativo, a piranha não escuta nem fala.

Quem liga e desliga é o botão de reunião do PC (meeting_button.pyw), pela rede
(POST /meeting na porta da água). O PC repete o aviso a cada 20 s; se o aviso
parar de chegar (PC dormiu, app fechou), o modo reunião acaba sozinho depois de
MEETING_TIMEOUT_S, para a piranha nunca ficar muda para sempre.
"""
import threading, time
import config

TIMEOUT = getattr(config, "MEETING_TIMEOUT_S", 120)

_lock = threading.Lock()
_until = 0.0
_was_on = False
_end_callbacks = []


def on_end(fn):
    """Registra uma função para rodar quando a reunião acabar (ex.: anunciar lembretes guardados)."""
    _end_callbacks.append(fn)


def set_meeting(on):
    """Liga (renova) ou desliga o modo reunião."""
    global _until
    with _lock:
        _until = time.monotonic() + TIMEOUT if on else 0.0
    active()                                    # registra a mudança no log


def active():
    global _was_on
    on = time.monotonic() < _until
    with _lock:
        changed = on != _was_on
        _was_on = on
    if changed:
        print("[reunião] começou: piranha calada e sem ouvir" if on else "[reunião] acabou: piranha de volta")
        if not on:
            for fn in _end_callbacks:
                threading.Thread(target=fn, daemon=True).start()
    return on


def status():
    return {"meeting": active(), "seconds_left": max(0, round(_until - time.monotonic()))}
