#!/usr/bin/env bash
# Instalación local sin tocar el sistema: crea un venv en ~/.local/share.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
VENV="$DATA_HOME/arch-updater/venv"

echo "==> Creando entorno virtual en $VENV"
python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip setuptools wheel

if ! "$VENV/bin/python" -c "import PySide6" >/dev/null 2>&1; then
    echo "==> PySide6 no encontrado en el sistema; instalando PySide6-Essentials"
    "$VENV/bin/pip" install --quiet PySide6-Essentials
fi

echo "==> Instalando arch-updater"
"$VENV/bin/pip" install --quiet --no-deps --editable "$ROOT"

mkdir -p "$HOME/.local/bin" "$DATA_HOME/applications"
ln -sf "$VENV/bin/arch-updater" "$HOME/.local/bin/arch-updater"
install -m644 "$ROOT/resources/arch-updater.desktop" "$DATA_HOME/applications/arch-updater.desktop"

echo
echo "Instalado en $VENV"
echo "Asegúrate de tener ~/.local/bin en PATH:"
echo '  export PATH="$HOME/.local/bin:$PATH"'
echo
if ! command -v checkupdates >/dev/null 2>&1; then
    echo
    echo "Aviso: 'checkupdates' no está instalado."
    echo "Para comprobaciones exactas instala pacman-contrib:"
    echo "  sudo pacman -S pacman-contrib"
fi
