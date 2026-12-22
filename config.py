# =============================================================================
#  CONFIGURAÇÕES DA PIRANHA: tudo que dá para ajustar fica aqui.
#  Depois de mudar algo, reinicie o main.py (Ctrl+C e rode de novo).
#
#  Chaves secretas (ANTHROPIC_API_KEY, FISH_API_KEY) e a chave do Kinvila
#  (KINVILA_DEVICE_KEY) NÃO ficam aqui: ficam no arquivo .env, que não deve ser compartilhado.
# =============================================================================


# -----------------------------------------------------------------------------
#  1. SERVOS
#  Ângulos em graus. 90 = posição do meio.
#  channel = porta da placa PCA9685 onde o servo está ligado (0 a 15)
#  min / max = limites seguros (o servo nunca passa disso)
#  rest = posição de descanso
#  pulse = largura de pulso em microssegundos para 0° e 180° (calibração do servo)
#  reverse=True = servo montado ao contrário (o código espelha o ângulo)
#  >>> COPIE AQUI OS SEUS VALORES CALIBRADOS DO config.py ANTIGO <<<
# -----------------------------------------------------------------------------
PAN = dict(channel=0, min=20, max=160, rest=90, pulse=(450, 2600))                  # giro (esquerda/direita)
TILT = dict(channel=1, min=100, max=120, rest=95, pulse=(600, 2400), reverse=True)   # inclinação (cima/baixo)
JAW  = dict(channel=2, min=10,  max=180,  rest=0,  pulse=(600, 2400))                     # boca
JAW_OPEN = 45          # ângulo da boca toda aberta (mais perto de rest = abre menos)


# -----------------------------------------------------------------------------
#  2. RASTREAMENTO DO ROSTO (tracker.py)
# -----------------------------------------------------------------------------
CAMERA_SIZE = (320, 240)   # resolução usada para achar o rosto (menor = mais rápido)
GAIN = 3.0                 # quanto corrige por quadro quando o rosto está na borda da imagem
DEADZONE = 0.10            # ignora desvios pequenos, para não tremer com você parada
MAX_SPEED = 4.0            # graus por quadro: o máximo que a cabeça anda de uma vez
SLEEP_AFTER = 600          # segundos sem ver ninguém até ela "dormir" (cabeça caída)
PAN_SIGN, TILT_SIGN = -1, -1   # se um eixo segue para o lado errado, troque o sinal dele


# -----------------------------------------------------------------------------
#  3. VOZ (voice.py)
# -----------------------------------------------------------------------------
VOICE_ENGINE = "fish"      # "fish" = Fish Audio (nuvem, entende "[abusada]")
                           # "piper" = Piper no Pi (grátis, offline, ignora as direções)
FISH_MODEL = "drama-3"     # modelo da Fish Audio: "drama-3", "s3-pro" ou "s3-pro-free" (grátis)
FISH_VOICE_ID = ""   # ID da voz escolhida na biblioteca da Fish Audio
PIPER_VOICE = "pt_BR-faber-medium"   # voz do Piper: "pt_BR-faber-medium", "pt_BR-cadu-medium", "pt_BR-jeff-medium"

# Como a boca acompanha a fala
JAW_LOUD = 5000            # volume que abre a boca toda. Maior = boca abre menos na fala normal
JAW_QUIET = 0.1            # abaixo disso (0 a 1) a boca fica fechada. Maior = ignora sons baixinhos
JAW_SPEED = 15             # graus por atualização. Menor = mais suave; maior = acompanha mais rápido


# -----------------------------------------------------------------------------
#  4. ALTO-FALANTE
# -----------------------------------------------------------------------------
SPEAKER_MAC = None         # alto-falante USB: deixe None.
                           # Bluetooth: coloque o endereço, ex.: "AA:BB:CC:11:22:33"
BT_DELAY = 0.2             # só Bluetooth: segundos que o som atrasa (segura a boca). Ajuste com "Pa. Pa. Pa."
WAKE_PAD = 0.4             # só Bluetooth: silêncio no começo para não cortar a primeira palavra


# -----------------------------------------------------------------------------
#  5. OUVIDO (listen.py)
# -----------------------------------------------------------------------------
WAKE_WORD = "piranha"      # palavra que acorda a piranha
MIC_DEVICE = None          # None = microfone padrão do sistema (escolha com: wpctl set-default)
SILENCE_RMS = 1200          # abaixo desse volume conta como silêncio. Meça com: python3 listen.py --nivel
END_SILENCE = 0.6          # segundos de silêncio que encerram o seu pedido (suba se ela te cortar)
MAX_COMMAND = 10           # duração máxima de um pedido, em segundos
PRE_ROLL = 2.0             # guarda os últimos segundos, para "Piranha, marca X" dito de uma vez
MUTE_AFTER_SPEAKING = 0.6  # ignora o microfone um pouco depois de ela falar (para não ouvir a si mesma)
ANSWER_WINDOW = 8          # quando ela faz uma pergunta: segundos esperando você começar a responder

TRANSCRIBER = "fish"       # quem transforma o pedido em texto:
                           # "fish"    = Fish Audio, nuvem: o mais preciso, precisa de crédito
                           # "whisper" = Whisper no Pi: grátis e offline, bom em português (~1-3 s)
                           # "vosk"    = Vosk no Pi: grátis, offline e o mais rápido, mas erra mais
FISH_ASR_MODEL = "transcribe-2-pro"   # modelo de transcrição da Fish Audio
WHISPER_SIZE = "base"      # Whisper: "base" é mais rápido; "small" entende melhor


# -----------------------------------------------------------------------------
#  6. CÉREBRO (brain.py)
# -----------------------------------------------------------------------------
CLAUDE_MODEL = "claude-haiku-5-5"   # "claude-haiku-5-5" = rápido e barato; "claude-sonnet-5-5" = mais esperto
MAX_WEB_SEARCHES = 2       # buscas na web por pergunta (cada busca custa ~1 centavo). 0 = sem busca


# -----------------------------------------------------------------------------
#  7. LOCALIZAÇÃO (clima, notícias locais, horários)
# -----------------------------------------------------------------------------
CIDADE = ""
ESTADO = ""
PAIS = "US"                       # código de 2 letras do país
FUSO = "America/Los_Angeles"      # fuso horário
UNIDADE_TEMPERATURA = "celsius"   # "celsius" ou "fahrenheit"


# -----------------------------------------------------------------------------
#  8. ÁGUA (water.py)
# -----------------------------------------------------------------------------
WATER_INTERVAL_MIN = 20    # minutos entre lembretes (e depois de cada gole)
WORK_START = 9             # lembretes só a partir desta hora...
WORK_END = 17              # ...e até esta hora (17 = até 16:59)
WORK_DAYS = [0, 1, 2, 3, 4]   # dias com lembrete: 0 = segunda ... 6 = domingo
BOTTLE_ML = 710            # tamanho da sua garrafa, em ml
GUESS_SIPS = 8             # chute de goles por garrafa, até ter histórico
AVERAGE_OVER = 5           # a média de goles por garrafa usa as últimas N garrafas
WATER_PORT = 8090          # porta que a garrafinha do desktop usa (se mudar, mude também no water_button.pyw)

# 9. MODO REUNIÃO
MEETING_TIMEOUT_S = 120    # se o PC parar de avisar, a reunião acaba sozinha depois desses segundos

# Ajustes pessoais (fora do GitHub): config_local.py sobrescreve qualquer linha acima
try:
    from config_local import *
except ImportError:
    pass