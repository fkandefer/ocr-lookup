#!/bin/zsh
# Creates the .venv environment with dependencies and prepares the database directory.
set -e
DIR="${0:A:h}"
cd "$DIR"
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.txt
mkdir -p db
chmod +x ocrlookup
echo "Done. Try: ./ocrlookup snap --gui"
