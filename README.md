# 🌱 Smart Piranha

Uma planta carnívora robô que mora na mesa: segue o seu rosto, fala com voz de personagem,
lembra de beber água, alongar e almoçar, e responde quando você chama **"Piranha!"**,
marcando rotinas e criando lembretes e tarefas no Kinvila, o dashboard da família.

Roda num **Raspberry Pi 5** com uma placa de servos PCA9685, câmera IMX708, microfone e
alto-falante USB.

## O que ela faz

| Recurso | Como funciona |
|---|---|
| Segue o rosto | Câmera na cabeça + detector YuNet (OpenCV) movendo os servos de giro e inclinação |
| Fala | Fish Audio (nuvem, com direção de voz) ou Piper (offline), com a boca sincronizada ao som |
| Ouve "Piranha" | Vosk offline para a palavra de ativação; Fish Audio, Whisper ou Vosk para transcrever |
| Entende pedidos | Claude API com ferramentas: rotinas, lembretes, tarefas, agenda, água e busca na web |
| Água | Lembra a cada 20 min no horário de trabalho; conta goles e garrafas |
| Lembretes falados | Horário fixo ou com frequência (`reminders.json`) |
| Modo reunião | Botão no PC deixa a piranha calada e surda; os lembretes ficam para depois |

## Arquivos

| Arquivo | O que é |
|---|---|
| `main.py` | Liga tudo: água, rastreamento, ouvido e lembretes |
| `config.py` | **Todos os ajustes**, com comentários: servos, voz, ouvido, localização, água... |
| `motion.py` | Movimento suave e seguro dos servos |
| `tracker.py` | Rastreamento do rosto |
| `voice.py` | Gera a fala (Fish Audio ou Piper) e mexe a boca |
| `talk.py` | Garante uma fala por vez; guarda lembretes durante reuniões |
| `listen.py` | Ouvido: palavra de ativação, gravação e transcrição |
| `brain.py` | Personalidade e ferramentas da Claude |
| `dashboard.py` | Cliente da API do Kinvila |
| `water.py` | Lembrete de água + servidor HTTP (porta 8090) para os apps do desktop |
| `meeting.py` | Estado do modo reunião |
| `reminders.json` | Lembretes falados |
| `desktop/water_button.pyw` | App do PC: garrafinha que esvazia a cada gole |
| `desktop/meeting_button.pyw` | App do PC: botão de modo reunião |
| `setup_listen.sh` | Instala o que o ouvido precisa |

## Instalação no Pi

```bash
sudo apt install -y python3-picamera2 python3-opencv libportaudio2
git clone <este repo> ~/piranha && cd ~/piranha
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && nano .env && chmod 600 .env
```

Modelos (ficam fora do Git):

```bash
# detector de rosto (versão 2022, compatível com OpenCV 4.6)
wget -O face_detection_yunet.onnx https://github.com/opencv/opencv_zoo/raw/91fb0290f50896f38a0ab1e558b74b16bc009428/models/face_detection_yunet/face_detection_yunet_2022mar.onnx
# palavra de ativação (Vosk, português)
wget https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip && unzip vosk-model-small-pt-0.3.zip && rm vosk-model-small-pt-0.3.zip
# só se usar o Piper como voz
python3 -m piper.download_voices pt_BR-faber-medium
```

Depois, ajuste o `config.py` (calibração dos servos, voz, localização). Ajustes pessoais, como
a sua cidade e o ID da sua voz na Fish Audio, podem ir num `config_local.py` (fica fora do Git):

```python
# config_local.py: sobrescreve qualquer linha do config.py
CIDADE = "Sua cidade"
ESTADO = "Seu estado"
FISH_VOICE_ID = "id-da-sua-voz"
```

E rode:

```bash
python3 main.py
```

## Testes rápidos

```bash
python3 voice.py "Oi Amanda!"          # voz e boca
python3 voice.py --warm                # pré-gera as frases fixas
python3 listen.py --nivel              # volume do microfone (para SILENCE_RMS)
python3 listen.py                      # só o ouvido
python3 brain.py "marca alongamento"   # cérebro, sem microfone
python3 water.py --test                # água com lembrete a cada 1 min
python3 tracker.py                     # só o rastreamento
```

## Apps do desktop (Windows)

Copie a pasta `desktop/` para o PC e ajuste `PIRANHA = "http://IP-DO-PI:8090"` no topo de cada
arquivo. Abra com dois cliques (ou `pythonw arquivo.pyw`). Para abrir com o Windows, crie um
atalho em `shell:startup`.

## Segredos

As chaves ficam em `.env` (veja `.env.example`) e os ajustes pessoais em `config_local.py`.
O `.gitignore` mantém os dois fora do repositório.
