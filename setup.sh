#!/bin/zsh
# Tworzy środowisko .venv z zależnościami i przygotowuje katalog bazy.
set -e
DIR="${0:A:h}"
cd "$DIR"
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.txt
mkdir -p db
chmod +x ocrlookup
echo "Gotowe. Spróbuj: ./ocrlookup snap --gui"
