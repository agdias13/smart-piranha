"""Ouvido da piranha: espera "piranha", grava o pedido, transcreve e responde.

- A palavra de ativação é reconhecida offline pelo Vosk (sem custo, sempre ligado).
- O pedido é transcrito (Fish Audio, Whisper ou Vosk: TRANSCRIBER no config.py) e entendido pela Claude (brain.py).
- Funciona dos dois jeitos: "Piranha, marca alongamento" de uma vez,
  ou "Piranha." ... (ela pergunta o que você quer) ... "Marca alongamento".
- O "piranha" só vale com certeza acima de WAKE_CONF; palavras parecidas (WAKE_DECOYS) não acordam.
- Ao ouvir "piranha" ela acorda (se estava dormindo) e dá uma mordidinha na hora e fala um "Hmm..." enquanto pensa.
- Quando ela faz uma pergunta, escuta a resposta direto por ANSWER_WINDOW segundos, sem precisar do "piranha".
- Enquanto a piranha fala, o microfone é ignorado, para ela não ouvir a si mesma.
- "Deixa quieto", "nada não", "esquece"... cancelam o pedido (lista em CANCEL_PHRASES no config.py).
- Em reunião (botão de reunião do PC), ela não escuta nada.
- Se o microfone parar de mandar som (MIC_TIMEOUT segundos), ele é reaberto sozinho.

Testes:
    python3 listen.py --nivel     mostra o volume do microfone (para ajustar SILENCE_RMS no config.py)
    python3 listen.py             roda só o ouvido (sem rastreamento nem lembretes)
"""
import collections, io, json, os, queue, random, re, sys, threading, time, urllib.error, urllib.request, uuid, wave
from pathlib import Path
import numpy as np
import sounddevice as sd
from vosk import KaldiRecognizer, Model, SetLogLevel
from talk import awake, busy, listening, speak, speak_async
import brain
import config
import meeting
import voice
from motion import jaw

def _cfg(name, default):
    """Lê um ajuste do config.py; se a linha não existir lá, usa o padrão."""
    return getattr(config, name, default)


# Ajustes (mude no config.py, seção OUVIDO)
WAKE_WORD = _cfg("WAKE_WORD", "piranha")
WAKE_CONF = _cfg("WAKE_CONF", 0.85)   # certeza mínima (0 a 1) para aceitar "piranha". Suba se ela acordar à toa
# Palavras parecidas com "piranha": dão ao Vosk outra opção além de "piranha" para sons parecidos.
WAKE_DECOYS = _cfg("WAKE_DECOYS", [
    "pirata", "pirâmide", "piano", "piada", "picanha", "aranha", "banha", "manha", "ganha",
    "pirralha", "paranhos", "para", "pira", "ranha", "cara", "piranhas",
])
MIC_DEVICE = _cfg("MIC_DEVICE", None)
SILENCE_RMS = _cfg("SILENCE_RMS", 650)
END_SILENCE = _cfg("END_SILENCE", 0.6)
MAX_COMMAND = _cfg("MAX_COMMAND", 10)
PRE_ROLL = _cfg("PRE_ROLL", 2.0)
MUTE_AFTER_SPEAKING = _cfg("MUTE_AFTER_SPEAKING", 0.6)
ANSWER_WINDOW = _cfg("ANSWER_WINDOW", 8)      # segundos para começar a responder uma pergunta dela
MAX_QUESTIONS = 2                             # perguntas por pedido; depois disso ela desiste
TRANSCRIBER = _cfg("TRANSCRIBER", "fish")
WHISPER_SIZE = _cfg("WHISPER_SIZE", "base")
ASR_MODEL = _cfg("FISH_ASR_MODEL", "transcribe-2-pro")
CANCEL_PHRASES = _cfg("CANCEL_PHRASES", [
    "deixa quieto", "deixa pra la", "deixa para la", "nada nao", "nada", "esquece",
    "cancela", "cancelar", "nao precisa", "nao e nada", "deixa", "foi engano",
])
MIC_TIMEOUT = _cfg("MIC_TIMEOUT", 3)          # segundos sem som do microfone = travou, reabre

HERE = Path(__file__).resolve().parent
RATE = 16000
BLOCK = 4000                    # 0,25 s de áudio por bloco
VOSK_MODEL = HERE / "vosk-model-small-pt-0.3"
WHISPER_HINT = "Piranha, marca alongamento. Me lembra de ligar pro contador sexta. Acabei a garrafa."

ASR_URL = "https://api.fish.audio/v1/asr"

# Frases curtinhas que tocam do cache enquanto ela pensa
THINKING = [
    "[pensativa] Hmm, deixa eu ver...",
    "[abusada] Calma, tô pensando!",
    "[animada] Já vai, já vai!",
]
ASK_AGAIN = "[impaciente] Hm? Fala, tô ouvindo."
ERROR = "[sem graça] Ih, deu ruim. Tenta de novo?"
NO_ANSWER = "[dando de ombros] Deixa pra lá, então."
CANCELED = [
    "[dando de ombros] Tá bom, então.",
    "[revirando os olhos] Me acordou à toa, né?",
    "[tranquila] Beleza, deixa quieto.",
]

_q = queue.Queue()
_vosk_model = None
_whisper = None


class MicStalled(Exception):
    """O microfone parou de mandar áudio."""


def _callback(indata, frames, t, status):
    _q.put(bytes(indata))


def _get():
    """Próximo bloco do microfone. Se nada chegar em MIC_TIMEOUT segundos, o microfone travou."""
    try:
        return _q.get(timeout=MIC_TIMEOUT)
    except queue.Empty:
        raise MicStalled()


def _rms(block):
    a = np.frombuffer(block, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(a ** 2))) if len(a) else 0.0


def _seconds(block):
    return len(block) / 2 / RATE


def _drain():
    while not _q.empty():
        _q.get_nowait()


def _record(pre=(), wait_for_speech=1.2):
    """Grava até END_SILENCE de silêncio depois da fala (ou desiste se ninguém falar)."""
    listening.set()                                  # a cabeça para enquanto grava
    try:
        return _record_audio(pre, wait_for_speech)
    finally:
        listening.clear()


def _record_audio(pre, wait_for_speech):
    frames = list(pre)
    heard, silent, t = False, 0.0, 0.0
    levels = []
    while t < MAX_COMMAND:
        b = _get()
        frames.append(b)
        dt = _seconds(b)
        t += dt
        level = _rms(b)
        levels.append(level)
        if level > SILENCE_RMS:
            heard, silent = True, 0.0
        else:
            silent += dt
        if silent >= END_SILENCE and (heard or t >= wait_for_speech):
            break
    if levels:                                       # para ajustar SILENCE_RMS com a piranha montada
        tail = levels[-int(END_SILENCE / 0.25) - 2:]
        print(f"[ouvido] volume na gravação: menor {min(levels):.0f}, maior {max(levels):.0f}, "
              f"final {' '.join(f'{x:.0f}' for x in tail)}  (SILENCE_RMS = {SILENCE_RMS})")
    return b"".join(frames)


def _record_answer(seconds):
    """Espera a resposta a uma pergunta por até `seconds`. Devolve (áudio, segundos que sobraram da janela).

    Áudio None = ninguém falou, ou começou uma reunião. Se a piranha falar no meio (ex.: lembrete de água),
    joga fora o que gravou e recomeça a janela depois, para não ouvir a si mesma.
    """
    before = collections.deque(maxlen=2)             # um pouco antes da fala, para não cortar o começo
    frames, silent, spoken, left, mute = [], 0.0, 0.0, seconds, 0.0
    listening.set()
    try:
        while True:
            b = _get()
            dt = _seconds(b)
            if meeting.active():
                return None, 0
            if busy.locked():
                before.clear()
                frames, silent, spoken, left, mute = [], 0.0, 0.0, seconds, MUTE_AFTER_SPEAKING
                continue
            if mute > 0:
                mute -= dt
                continue
            loud = _rms(b) > SILENCE_RMS
            if not frames:
                left -= dt
                before.append(b)
                if loud:
                    frames = list(before)
                elif left <= 0:
                    return None, 0
                continue
            frames.append(b)
            spoken += dt
            silent = 0.0 if loud else silent + dt
            if silent >= END_SILENCE or spoken >= MAX_COMMAND:
                return b"".join(frames), left - spoken
    finally:
        listening.clear()


def _listen_answer():
    """Janela de escuta depois de uma pergunta. Devolve o texto da resposta, ou None se ninguém respondeu."""
    end = time.time() + MUTE_AFTER_SPEAKING          # deixa passar o fim da própria voz
    while time.time() < end:
        _get()
    _drain()
    print(f"[ouvido] esperando a resposta ({ANSWER_WINDOW} s)...")
    left = ANSWER_WINDOW
    while left > 0:
        pcm, left = _record_answer(left)
        if pcm is None:
            return None
        text = _strip_wake(transcribe(pcm))
        if len(text) >= 2:
            return text
    return None                                      # só barulho


def _wav_bytes(pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


def transcribe(pcm):
    """Transforma o áudio do pedido em texto, com o serviço escolhido em TRANSCRIBER."""
    if TRANSCRIBER == "whisper":
        return _transcribe_whisper(pcm)
    if TRANSCRIBER == "vosk":
        return _transcribe_vosk(pcm)
    return _transcribe_fish(pcm)


def _load_whisper():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        print(f"[ouvido] carregando Whisper '{WHISPER_SIZE}' (na 1ª vez ele baixa o modelo)...")
        _whisper = WhisperModel(WHISPER_SIZE, device="cpu", compute_type="int8")
    return _whisper


def _transcribe_whisper(pcm):
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    segments, _ = _load_whisper().transcribe(audio, language="pt", beam_size=1, initial_prompt=WHISPER_HINT)
    return " ".join(seg.text for seg in segments).strip()


def _transcribe_vosk(pcm):
    rec = KaldiRecognizer(_vosk_model, RATE)          # sem gramática: reconhece qualquer frase
    rec.AcceptWaveform(pcm)
    return json.loads(rec.FinalResult()).get("text", "").strip()


def _transcribe_fish(pcm):
    """Manda o áudio para a ASR da Fish Audio (multipart/form-data) e devolve o texto."""
    boundary = uuid.uuid4().hex
    body = b""
    for name, value in (("language", "pt"), ("ignore_timestamps", "true"),
                        ("diarize", "false"), ("tag_audio_events", "false")):
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
                 f"{value}\r\n").encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"pedido.wav\"\r\n"
             f"Content-Type: audio/wav\r\n\r\n").encode() + _wav_bytes(pcm) + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(ASR_URL, data=body, headers={
        "Authorization": f"Bearer {os.environ['FISH_API_KEY']}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "model": ASR_MODEL,             # exato: sem ele a API usa transcribe-1
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read()).get("text", "").strip()


def _strip_wake(text):
    """Tira o "piranha" do começo: "Piranha, marca alongamento" -> "marca alongamento"."""
    return re.sub(rf"^\W*{WAKE_WORD}\W*", "", text, flags=re.IGNORECASE).strip()


def _plain(text):
    """Minúsculas, sem acentos e sem pontuação: "Nada, não!" -> "nada nao"."""
    import unicodedata
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def _is_cancel(text, answering=False):
    """True se o pedido inteiro é só um "deixa quieto" (com, no máximo, um "ah", "não", "piranha"...).

    answering=True (resposta a uma pergunta): só "ok" ou "não" é uma resposta, não um cancelamento.
    """
    words = _plain(text)
    for filler in ("ah", "ai", "hum", "hmm", "ok", "ta", "tudo bem", "nao", "piranha", "por enquanto"):
        words = re.sub(rf"\b{filler}\b", " ", words)
    words = " ".join(words.split())
    phrases = [_plain(p) for p in CANCEL_PHRASES]
    plain = _plain(text)
    return plain in phrases or words in phrases or (words == "" and not answering)


def _chomp():
    """Mordidinha rápida quando ouve "piranha": reage na hora, sem som (o microfone segue gravando)."""
    def go():
        closed = config.JAW["rest"]
        jaw.aim(closed + 0.6 * (config.JAW_OPEN - closed))
        for _ in range(5):
            jaw.step(max_speed=20)
            time.sleep(0.02)
        jaw.rest()
        for _ in range(5):
            jaw.step(max_speed=20)
            time.sleep(0.02)
    threading.Thread(target=go, daemon=True).start()


def _prepare(text):
    """Gera (ou acha no cache) o áudio da frase, sem tocar."""
    try:
        voice._wav_for(text)
    except Exception as e:
        print(f"[ouvido] não consegui preparar a fala: {e}")


def _handle_request(pre):
    t0 = time.time()
    pcm = _record(pre)
    t_rec = time.time()
    text = _strip_wake(transcribe(pcm))
    t_asr = time.time()
    if len(text) < 2:                                   # disse só "piranha"
        speak(ASK_AGAIN)
        _drain()
        t0 = time.time()
        pcm = _record(wait_for_speech=5)
        t_rec = time.time()
        text = _strip_wake(transcribe(pcm))
        t_asr = time.time()
        if len(text) < 2:
            print("[ouvido] não ouvi pedido nenhum")
            return
    print(f"[ouvido] pedido: {text!r}  (gravação {t_rec - t0:.1f} s, transcrição {t_asr - t_rec:.1f} s)")
    if _is_cancel(text):
        print("[ouvido] pedido cancelado")
        speak(random.choice(CANCELED))
        return

    pending = None
    for asked in range(MAX_QUESTIONS + 1):              # o pedido e, se ela perguntar, as respostas
        pending = _reply_to(text, pending, asked < MAX_QUESTIONS, t0, t_asr)
        if not pending:
            return
        text = _listen_answer()
        t0 = t_asr = time.time()
        if text is None:
            print("[ouvido] ninguém respondeu, desisti do pedido")
            speak(NO_ANSWER, wait=False)                # wait=False: em reunião, não guarda para depois
            return
        print(f"[ouvido] resposta à pergunta: {text!r}")
        if _is_cancel(text, answering=True):
            print("[ouvido] pedido cancelado")
            speak(random.choice(CANCELED), wait=False)
            return


def _reply_to(text, pending, can_ask, t0, t_asr):
    """Pensa e fala. Devolve o pedido pendente se ela fez uma pergunta e dá para ouvir a resposta."""
    speak_async(random.choice(THINKING), wait=False)    # "Hmm..." enquanto a Claude pensa
    reply, pending = brain.converse(text, pending, can_ask)
    t_brain = time.time()
    _prepare(reply)                                     # gera a voz enquanto o "Hmm" ainda toca
    t_voice = time.time()
    print(f"[ouvido] resposta: {reply!r}  (cérebro {t_brain - t_asr:.1f} s, voz {t_voice - t_brain:.1f} s, "
          f"total {t_voice - t0:.1f} s até começar a falar)")
    if pending and meeting.active():                    # pergunta não pode ficar guardada para depois da reunião
        print("[ouvido] começou uma reunião, desisti da pergunta")
        return None
    return pending if speak(reply) else None


def _vocabulary(model_dir):
    """Palavras que o modelo Vosk conhece (vazio se não der para ler)."""
    words = model_dir / "graph" / "words.txt"
    try:
        return {line.split()[0] for line in words.read_text().splitlines() if line.strip()}
    except Exception:
        return set()


def _wake_grammar(model_dir):
    vocab = _vocabulary(model_dir)
    if vocab and WAKE_WORD not in vocab:
        print(f"[ouvido] atenção: '{WAKE_WORD}' não está no vocabulário do modelo Vosk")
    decoys = [w for w in WAKE_DECOYS if w != WAKE_WORD and (not vocab or w in vocab)]
    return json.dumps([WAKE_WORD, *decoys, "[unk]"])


def _wake_confidence(result):
    """Certeza (0 a 1) de que a frase final do Vosk tem a palavra de acordar; 0 se não tem."""
    words = json.loads(result).get("result", [])
    return max((w.get("conf", 0) for w in words if w.get("word") == WAKE_WORD), default=0)


def run():
    SetLogLevel(-1)
    if not VOSK_MODEL.exists():
        print(f"[ouvido] modelo Vosk não encontrado em {VOSK_MODEL}. Veja as instruções de instalação.")
        return
    brain.start_context_refresher()                     # rotinas e lembretes em cache
    threading.Thread(target=lambda: [_prepare(t) for t in (*THINKING, *CANCELED, NO_ANSWER, brain.GIVE_UP, ASK_AGAIN, ERROR)],
                     daemon=True).start()               # frases curtas já no cache
    global _vosk_model
    _vosk_model = Model(str(VOSK_MODEL))
    rec = KaldiRecognizer(_vosk_model, RATE, _wake_grammar(VOSK_MODEL))
    rec.SetWords(True)                                  # dá a certeza de cada palavra
    if TRANSCRIBER == "whisper":
        _load_whisper()                                 # carrega já, para o 1º pedido não demorar
    while True:
        try:
            _listen(rec)
        except MicStalled:
            print("[ouvido] o microfone parou de mandar som. Reabrindo...")
        except sd.PortAudioError as e:
            print(f"[ouvido] erro no microfone: {e}. Tentando de novo em 2 s...")
        time.sleep(2)
        _drain()


def _listen(rec):
    """Abre o microfone e fica esperando "piranha". Sai com MicStalled se o microfone travar."""
    pre = collections.deque(maxlen=int(PRE_ROLL * RATE / BLOCK))
    mute_until = 0.0
    pending, pending_t = None, 0.0      # áudio guardado enquanto confere um possível "piranha"
    with sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16",
                           device=MIC_DEVICE, callback=_callback):
        print(f"[ouvido] escutando... diga '{WAKE_WORD}'")
        while True:
            b = _get()
            if busy.locked() or meeting.active():       # ela está falando, ou você está em reunião
                mute_until = time.time() + MUTE_AFTER_SPEAKING
                pre.clear()
                pending = None
                rec.Reset()
                continue
            if time.time() < mute_until:
                continue
            pre.append(b)
            if pending is not None:
                pending.append(b)
            if not rec.AcceptWaveform(b):
                # Parcial: só um "talvez". Começa a guardar o áudio e espera a frase fechar para conferir.
                if pending is None and WAKE_WORD in json.loads(rec.PartialResult()).get("partial", ""):
                    pending, pending_t = list(pre), time.time()
                elif pending is not None and time.time() - pending_t > MAX_COMMAND:
                    pending = None
                continue
            conf = _wake_confidence(rec.Result())
            frames, pending = pending, None
            if conf == 0:
                continue
            if conf < WAKE_CONF:
                print(f"[ouvido] parecia '{WAKE_WORD}' (certeza {conf:.2f}), ignorei")
                continue
            request_audio = frames or list(pre)     # tudo desde o "piranha", mesmo se passou de PRE_ROLL
            print(f"[ouvido] ouvi '{WAKE_WORD}'! (certeza {conf:.2f})")
            awake.set()                                 # acorda a cabeça, se estava dormindo
            _chomp()
            rec.Reset()
            try:
                _handle_request(request_audio)  # o pedido pode já ter vindo junto com o "piranha"
            except MicStalled:
                raise
            except urllib.error.HTTPError as e:
                print(f"[ouvido] erro {e.code}: {e.read()[:300].decode(errors='replace')}")
                speak(ERROR)
            except Exception as e:
                print(f"[ouvido] erro: {e}")
                speak(ERROR)
            pre.clear()
            _drain()
            mute_until = time.time() + MUTE_AFTER_SPEAKING
            print(f"[ouvido] pronto, escutando de novo... diga '{WAKE_WORD}'")


def show_levels(seconds=15):
    """Mostra o volume do microfone, para escolher SILENCE_RMS."""
    print("Fique em silêncio uns segundos, depois fale normalmente. Ctrl+C para sair.")
    with sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16",
                           device=MIC_DEVICE, callback=_callback):
        end = time.time() + seconds
        while time.time() < end:
            level = _rms(_get())
            print(f"{level:7.0f} " + "#" * int(level / 100))
    print(f"SILENCE_RMS deve ficar entre o nível do silêncio e o da sua fala (agora: {SILENCE_RMS}).")


if __name__ == "__main__":
    if "--nivel" in sys.argv:
        show_levels()
    else:
        run()
