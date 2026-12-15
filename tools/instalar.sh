#!/bin/bash
# Instala ssoo-us en un servidor de la asignatura, para todos los usuarios:
#
#   sudo bash tools/instalar.sh            instala (o actualiza)
#   sudo bash tools/instalar.sh --quitar   lo quita
#
# Instala el ssoo-us del directorio de arriba en /usr/local/bin/ssoo-us
# («ssoo-us provision ...», «ssoo-us diagnosis»). Se copia con otro nombre y
# después se renombra (mv): quien esté usando ssoo-us en ese momento sigue con
# la versión anterior, y nadie ve nunca un archivo a medias.
#
# Cada instalación lleva su versión: si ya hay instalado un ssoo-us distinto con
# la misma versión, no se instala (hay que subir VERSION en src/base.py y
# regenerarlo con tools/build.py); si es el mismo, no hay nada que hacer.
#
# DESTINO=RUTA instala en RUTA/bin en lugar de /usr/local, y SSOO_US=RUTA
# instala otro ssoo-us (los dos, para los tests).
#
# Se ejecuta como root: Python va siempre con -I, que no carga módulos del
# directorio actual ni de la carpeta del programa. ssoo-us, este script y sus
# carpetas tienen que ser de quien lanza sudo o de root, no ser enlaces
# simbólicos y no admitir escritura de nadie más: si no, otro usuario podría
# cambiar lo que se ejecuta como root o lo que queda en /usr/local/bin para
# todos.

set -euo pipefail
export LC_ALL=C
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SSOO_US="${SSOO_US:-$AQUI/../ssoo-us}"
[[ "$SSOO_US" == /* ]] || SSOO_US="./$SSOO_US"   # que ninguna orden la tome por una opción
DESTINO="${DESTINO:-/usr/local}"
PY=/usr/bin/python3

instalar_archivo() {   # ORIGEN DESTINO
    local temporal
    temporal="$(dirname "$2")/.$(basename "$2").nuevo.$$"
    install -m 755 "$1" "$temporal"
    mv -f "$temporal" "$2"
}

version() {   # ARCHIVO
    if [[ -f "$1" ]]; then "$PY" -I "$1" --version 2>/dev/null || echo "(no se puede ejecutar)"
    else echo "(no estaba)"; fi
}

if [[ ! -d "$DESTINO/bin" || ! -w "$DESTINO/bin" ]]; then
    echo "No puedo escribir en $DESTINO/bin: lánzalo con sudo." >&2
    exit 1
fi

if [[ "${1:-}" == "--quitar" ]]; then
    # Solo ssoo-us: /usr/local/sbin/ssoo-us-admin es de la herramienta de los servidores
    f="$DESTINO/bin/ssoo-us"
    if [[ -e "$f" ]]; then rm -f "$f"; echo "Quitado: $f"; else echo "No estaba: $f"; fi
    exit 0
elif [[ -n "${1:-}" ]]; then
    echo "Uso: sudo bash $0 [--quitar]" >&2
    exit 2
fi

[[ -f "$SSOO_US" ]] || { echo "No encuentro $SSOO_US" >&2; exit 1; }

# Quien instala: con sudo, el que lo lanza (SUDO_UID); sin él, el actual
uid="${SUDO_UID:-$(id -u)}"
CARPETA_SEGURA="Copia ssoo-us y tools/instalar.sh a una carpeta solo tuya (por ejemplo, la de mktemp -d)."

cumple() {   # RUTA EXPRESIÓN...: si RUTA cumple esa expresión de find
    local ruta=$1 salida
    shift
    if ! salida="$(find "$ruta" -maxdepth 0 \( "$@" \) -print)"; then
        echo "No se pueden comprobar los permisos de $1: no lo instalo." >&2
        exit 1
    fi
    [[ -n "$salida" ]]
}

# Lo que se instala (ssoo-us) y lo que sudo ejecuta como root (este script),
# con sus carpetas
for r in "$SSOO_US" "$(dirname "$SSOO_US")" "${BASH_SOURCE[0]}" "$(dirname "${BASH_SOURCE[0]}")"; do
    if [[ -L "$r" ]]; then
        echo "$r es un enlace simbólico: no lo instalo." >&2
        echo "$CARPETA_SEGURA" >&2
        exit 1
    fi
    if ! cumple "$r" -user 0 -o -user "$uid"; then
        echo "$r no es de root ni de quien lanza el instalador: no lo instalo." >&2
        echo "$CARPETA_SEGURA" >&2
        exit 1
    fi
    if cumple "$r" -perm -020 -o -perm -002; then
        echo "Otros usuarios pueden modificar $r: no lo instalo." >&2
        if [[ -d "$r" ]]; then echo "$CARPETA_SEGURA" >&2
        else echo "Quítales el permiso con: chmod go-w $r" >&2; fi
        exit 1
    fi
done

# Lo que necesita, en el python3 del sistema (el del #!)
"$PY" -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' \
    || { echo "$PY es anterior a Python 3.8." >&2; exit 1; }
"$PY" -I "$SSOO_US" --version >/dev/null || { echo "$SSOO_US no arranca con $PY." >&2; exit 1; }
if ! "$PY" -I -c "import yaml" 2>/dev/null; then
    echo "AVISO: $PY no tiene el módulo yaml: diagnosis no podrá hacer toda la revisión."
fi
if ! "$PY" -I -c "import libvirt" 2>/dev/null; then
    echo "AVISO: $PY no tiene el módulo libvirt: diagnosis no podrá hacer toda la revisión"
    echo "       y acceso no funcionará."
fi
if ! "$PY" -I -c "import prompt_toolkit" 2>/dev/null; then
    echo "AVISO: $PY no tiene prompt_toolkit: el asistente (ssoo-us provision --menu) no se"
    echo "       abrirá. Instálalo con: sudo apt install python3-prompt-toolkit"
fi

antes="$(version "$DESTINO/bin/ssoo-us")"
nueva="$("$PY" -I "$SSOO_US" --version)"
if [[ -f "$DESTINO/bin/ssoo-us" ]] && cmp -s "$SSOO_US" "$DESTINO/bin/ssoo-us"; then
    echo "ssoo-us: ya está instalada esta misma versión ($antes)."
elif [[ "$antes" == "$nueva" ]]; then
    echo "Ya hay instalado un ssoo-us distinto con la misma versión ($nueva)." >&2
    echo "Sube VERSION en src/base.py y regenéralo (python3 tools/build.py) antes de instalarlo." >&2
    exit 1
else
    instalar_archivo "$SSOO_US" "$DESTINO/bin/ssoo-us"
    echo "ssoo-us: $antes → $(version "$DESTINO/bin/ssoo-us")"
fi
ls -l "$DESTINO/bin/ssoo-us"
