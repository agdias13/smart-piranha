#!/usr/bin/env bash
# Instala o ouvido da piranha ("piranha, ...") no Pi. Pode rodar mais de uma vez.
set -e
cd ~/piranha
source .venv/bin/activate

echo "== 1/4 Instalando vosk e anthropic"
pip install -q vosk anthropic

echo "== 2/4 Modelo de voz do Vosk (português)"
if [ -d vosk-model-small-pt-0.3 ]; then
  echo "já está instalado"
else
  wget -q --show-progress https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip
  unzip -q vosk-model-small-pt-0.3.zip
  rm vosk-model-small-pt-0.3.zip
fi

echo "== 3/4 Conferindo o .env"
for key in ANTHROPIC_API_KEY FISH_API_KEY KINVILA_DEVICE_KEY; do
  if grep -q "^$key=" .env 2>/dev/null; then
    echo "ok: $key"
  else
    echo "FALTA: $key no ~/piranha/.env"
  fi
done

echo "== 4/4 Testando os módulos"
python3 -c "import vosk, anthropic, dashboard; print('ok: tudo importa')"

echo
echo "Microfones (Sources). O padrão tem um * na frente:"
wpctl status | sed -n '/Sources:/,/Filters:\|Sink endpoints:\|Source endpoints:/p' | head -n 12
echo
echo "Se o * não estiver no seu microfone: wpctl set-default <número>"
echo "Depois: python3 listen.py --nivel   e   python3 brain.py \"marca alongamento\""
