"""Voz da piranha: gera a fala, toca no alto-falante e mexe o jaw no ritmo.

Motor de voz (VOICE_ENGINE no config.py):
    "fish"   Fish Audio na nuvem (FISH_MODEL + FISH_VOICE_ID): entende direções como "[abusada]"
    "piper"  Piper no próprio Pi (PIPER_VOICE): grátis e offline, ignora as direções

say("texto") fala com a voz escolhida.
say("texto", mood="dramática") acrescenta a direção de voz: "[dramática] texto".

Cada frase é gerada uma vez e guardada em voice_cache/ (separado por motor e voz):
frases repetidas, como lembretes e confirmações, tocam na hora e sem custo.

Alto-falante: USB por padrão. Para Bluetooth, preencha SPEAKER_MAC no config.py
(reconecta sozinho e compensa o atraso do Bluetooth no jaw).

O som sai por um programa à parte (pw-play, ou aplay se não houver), e não pelo sounddevice:
assim tocar a fala nunca trava o microfone, que o ouvido mantém aberto o tempo todo.

Testes:
    python3 voice.py                         frase padrão
    python3 voice.py "Eu sou uma planta"     sua frase
    python3 voice.py --warm                  pré-gera as frases fixas (água e bom dia)
"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request, wave
from pathlib import Path
import numpy as np
import config
from motion import jaw

HERE = Path(__file__).resolve().parent


def _load_env():
    """Lê ~/piranha/.env (ANTHROPIC_API_KEY, FISH_API_KEY) sem biblioteca extra."""
    env = HERE / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()

def _cfg(name, default):
    """Lê um ajuste do config.py; se a linha não existir lá, usa o padrão."""
    return getattr(config, name, default)


# Ajustes (mude no config.py, seções VOZ e ALTO-FALANTE)
ENGINE = _cfg("VOICE_ENGINE", "fish")
MODEL = _cfg("FISH_MODEL", "drama-3")
VOICE_ID = _cfg("FISH_VOICE_ID", "eadc42d4ac1e4a2ebc287509636e509b")
PIPER_VOICE = _cfg("PIPER_VOICE", "pt_BR-faber-medium")
LOUD = _cfg("JAW_LOUD", 5000)
QUIET = _cfg("JAW_QUIET", 0.1)
JAW_SPEED = _cfg("JAW_SPEED", 15)
SPEAKER_MAC = _cfg("SPEAKER_MAC", None)
BT_DELAY = _cfg("BT_DELAY", 0.2)
WAKE_PAD = _cfg("WAKE_PAD", 0.4)

FISH_URL = "https://api.fish.audio/v1/tts"
CHUNK = 0.03                                    # segundos de som por atualização do jaw
CACHE = HERE / "voice_cache"
GREETING = "[acordando, abusada] Bom dia! A piranha acordou. Bora trabalhar?"
AUDIO_DELAY = BT_DELAY if SPEAKER_MAC else 0.0


def ensure_speaker():
    """Reconecta o alto-falante Bluetooth se ele caiu ou dormiu. Com USB, não faz nada."""
    if not SPEAKER_MAC:
        return
    info = subprocess.run(["bluetoothctl", "info", SPEAKER_MAC], capture_output=True, text=True).stdout
    if "Connected: yes" in info:
        return
    print("[voz] alto-falante desconectado, reconectando...")
    subprocess.run(["bluetoothctl", "connect", SPEAKER_MAC], capture_output=True, timeout=20)
    time.sleep(2)


PLAYER = shutil.which("pw-play") or shutil.which("aplay")


def _start_player(audio, rate):
    """Grava o áudio num WAV temporário e começa a tocar com pw-play/aplay. Devolve o processo."""
    tmp = Path(tempfile.gettempdir()) / "piranha_fala.wav"
    with wave.open(str(tmp), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(audio.tobytes())
    return subprocess.Popen([PLAYER, str(tmp)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def move_jaw_with(audio, rate):
    """Toca o áudio (array numpy int16) e mexe o jaw no ritmo."""
    if not PLAYER:
        print("[voz] não achei pw-play nem aplay. Instale com: sudo apt install pipewire-bin")
        return
    if SPEAKER_MAC:
        ensure_speaker()
        audio = np.concatenate([np.zeros(int(rate * WAKE_PAD), dtype=np.int16), audio])
    closed = config.JAW["rest"]
    n = int(rate * CHUNK)
    duration = len(audio) / rate
    player = _start_player(audio, rate)
    start = time.time() + AUDIO_DELAY
    try:
        for i in range(0, len(audio), n):
            time.sleep(max(0, start + i / rate - time.time()))
            chunk = audio[i:i + n].astype(np.float32)
            level = min(1.0, np.sqrt(np.mean(chunk ** 2)) / LOUD)
            if level < QUIET:
                level = 0
            jaw.aim(closed + level * (config.JAW_OPEN - closed))
            jaw.step(max_speed=JAW_SPEED)
        player.wait(timeout=duration + 5)        # nunca espera para sempre
    except subprocess.TimeoutExpired:
        print("[voz] o alto-falante travou; parei a fala para não travar a piranha")
        player.kill()
    finally:
        jaw.rest()
        jaw.step(max_speed=JAW_SPEED)


def _fetch(text):
    """Pede a fala para a Fish Audio e devolve os bytes do WAV."""
    body = json.dumps({"text": text, "reference_id": VOICE_ID,
                       "format": "wav", "latency": "balanced"}).encode()
    req = urllib.request.Request(FISH_URL, data=body, headers={
        "Authorization": f"Bearer {os.environ['FISH_API_KEY']}",
        "Content-Type": "application/json",
        "model": MODEL,                     # sempre exato: sem ele, a API usa e cobra s2.1-pro
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


_piper = None


def _piper_wav(text, path):
    """Gera a fala com o Piper, no próprio Pi. As direções [entre colchetes] são removidas."""
    global _piper
    if _piper is None:
        from piper import PiperVoice
        _piper = PiperVoice.load(str(HERE / f"{PIPER_VOICE}.onnx"))
    clean = re.sub(r"\[[^\]]*\]\s*", "", text).strip()   # o Piper leria "[animada]" em voz alta
    with wave.open(str(path), "wb") as f:
        _piper.synthesize_wav(clean, f)


def _wav_for(text):
    """Caminho do WAV desta frase, gerando (Fish Audio ou Piper) se ainda não estiver no cache."""
    who = f"fish|{MODEL}|{VOICE_ID}" if ENGINE == "fish" else f"piper|{PIPER_VOICE}"
    key = hashlib.sha1(f"{who}|{text}".encode()).hexdigest()[:16]
    path = CACHE / f"{key}.wav"
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        t0 = time.time()
        tmp = path.with_suffix(".tmp")
        if ENGINE == "piper":
            _piper_wav(text, tmp)
        else:
            tmp.write_bytes(_fetch(text))
        tmp.replace(path)                   # só vira .wav quando está completo
        print(f"[voz] {who.split('|')[1]} gerou em {time.time() - t0:.1f} s: {text}")
    return path


def _read_wav(path):
    with wave.open(str(path)) as f:
        rate, channels = f.getframerate(), f.getnchannels()
        audio = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
    if channels == 2:                       # o jaw usa um canal só
        audio = audio.reshape(-1, 2).mean(axis=1).astype(np.int16)
    return audio, rate


def say(text, mood=None):
    """Fala o texto com a voz da piranha. mood = direção de voz, ex.: "dramática, ofendida"."""
    if mood:
        text = f"[{mood}] {text}"
    try:
        path = _wav_for(text)
    except urllib.error.HTTPError as e:
        print(f"[voz] Fish Audio respondeu {e.code}: {e.read()[:300].decode(errors='replace')}")
        return
    except KeyError:
        print("[voz] FISH_API_KEY não encontrada. Confira o arquivo .env em ~/piranha")
        return
    except Exception as e:
        print(f"[voz] não consegui gerar a fala: {e}")
        return
    audio, rate = _read_wav(path)
    move_jaw_with(audio, rate)


def warm():
    """Pré-gera as frases fixas, para tocarem na hora desde o primeiro uso."""
    from water import REMINDERS, SIP_ACKS
    for text in [*REMINDERS, *SIP_ACKS, GREETING]:
        try:
            _wav_for(text)
        except Exception as e:
            print(f"[voz] falhou: {text} ({e})")
    print(f"Cache pronto: {len(list(CACHE.glob('*.wav')))} frases em {CACHE}")


if __name__ == "__main__":
    if "--warm" in sys.argv:
        warm()
    else:
        say(" ".join(sys.argv[1:]) or "Oi Amanda! Hora de beber água!",
            mood="abusada" if len(sys.argv) == 1 else None)
