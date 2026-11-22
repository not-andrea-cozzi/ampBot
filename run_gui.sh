#!/usr/bin/env bash
# Avvia la GUI QML di ampBot (ambiente conda py14).
eval "$(/home/coco/miniconda3/bin/conda 'shell.bash' 'hook' 2>/dev/null)" && conda activate py14

export PYTHONPATH=/home/coco/Documents/ampBot

# Se non hai un display grafico, esporta prima QT_QPA_PLATFORM=offscreen
# (es. QT_QPA_PLATFORM=offscreen ./run_gui.sh).

exec python -m gui.app
