#!/bin/bash
# Comprueba que están las herramientas que necesitan los tests de ssoo-us
# (unittest y bats) antes de lanzarlos, y dice cómo conseguir las que faltan.
#
#   bash tools/comprobar_entorno.sh
#
# El Python, el de SSOO_US_PYTHON o, si no, el de .venv (como tools/aceptacion.sh).
# Termina con 0 si está todo y con 1 si falta algo.
set -euo pipefail
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python="${SSOO_US_PYTHON:-$RAIZ/.venv/bin/python}"
faltan=()

if [[ ! -x "$python" ]]; then
    faltan+=("Python con las dependencias ($python): python3.11 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt")
else
    for modulo in yaml prompt_toolkit; do
        if ! "$python" -c "import $modulo" 2>/dev/null; then
            faltan+=("el módulo $modulo en $python: .venv/bin/pip install -r requirements-dev.txt")
        fi
    done
fi
for orden in qemu-img jq ssh-keygen script; do
    if ! command -v "$orden" >/dev/null; then
        faltan+=("$orden en el PATH (en macOS: brew install qemu jq)")
    fi
done
version="$(bash -c 'echo "${BASH_VERSINFO[0]}"' 2>/dev/null || echo 0)"
if (( version < 4 )); then
    faltan+=("bash 4 o posterior en el PATH (en macOS: brew install bash y export PATH=/opt/homebrew/bin:\$PATH)")
fi
if [[ ! -x "$RAIZ/tests/aceptacion/bats/bats-core/bin/bats" ]]; then
    faltan+=("bats: git submodule update --init")
fi

if (( ${#faltan[@]} )); then
    echo "Faltan, para los tests:" >&2
    printf '  - %s\n' "${faltan[@]}" >&2
    exit 1
fi
echo "Entorno de tests completo."
