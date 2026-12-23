"""ssoo-us: herramientas de la asignatura Sistemas Operativos para crear y
diagnosticar máquinas virtuales con cloud-init en los servidores de la
asignatura.

Asignatura Sistemas Operativos, Universidad de Sevilla.
https://github.com/davgutavi/ssoo-us

Este archivo se genera con tools/build.py a partir de src/: no lo edite a mano.
"""

import base64
import contextlib
import difflib
import fcntl
import glob
import grp
import hashlib
import io
import ipaddress
import json
import os
import pwd
import random
import re
import shlex
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import termios
import textwrap
import time
import traceback
import unicodedata
import xml.etree.ElementTree as ET

try:
    import yaml
except ImportError:  # diagnosis: sin PyYAML se omiten las comprobaciones de estructura
    yaml = None

# Cada instalación en los servidores lleva su versión (tools/instalar.sh no
# instala un ssoo-us distinto con la misma): se sube con cada una. X.Y.Z:
# Z para correcciones, Y para novedades, X si cambia la forma de usarlo.
VERSION = "1.8.0"
PROGRAMA = "ssoo-us"


# --- Lo que comparten provision y diagnosis ----------------------------------
#
# provision lo genera y diagnosis lo comprueba: si cambia, cambia en los dos.

IMAGEN_NOBLE = "noble-server-cloudimg-amd64.img"     # Ubuntu 24.04 (manual, 5.4.1)
TAM_IMAGEN_BASE = 3758096384          # 3.5 GiB, la publicada (manual, 5.4.1)
INTERFAZ_VM = "enp1s0"
DNS_DE_LA_US = ("150.214.186.69", "150.214.130.15")
# Contraseña de consola de 'root' en las máquinas de provision (la misma que usa
# el manual de laboratorio)
PASS_CONSOLA = "s1st3mas"


# --- Órdenes externas -------------------------------------------------------

def entorno_ordenes(extra=None):
    """Entorno de las órdenes externas.

    LC_ALL=C: salidas en inglés y formato neutro (warcry y megadeth responden en
    español). LIBVIRT_DEFAULT_URI=qemu:///system: sin una sesión de login, o con
    la variable heredada (el libvirt de Homebrew pone qemu:///session), virsh se
    conectaría a otro libvirt y no vería ninguna máquina. Como en ci-provision,
    solo para desarrollo se puede cambiar con CI_PROVISION_LIBVIRT_URI.
    """
    entorno = dict(os.environ, LC_ALL="C", LANG="C")
    entorno["LIBVIRT_DEFAULT_URI"] = (os.environ.get("CI_PROVISION_LIBVIRT_URI")
                                      or "qemu:///system")
    if extra:
        entorno.update(extra)
    return entorno


class TiempoAgotado(Exception):
    """Una orden externa no ha terminado en su límite de tiempo (ya está muerta)."""

    def __init__(self, argv, limite):
        Exception.__init__(self, argv, limite)
        self.argv = argv
        self.limite = limite


def ejecutar(argv, timeout=None, entrada=None, entorno=None, sin_terminal=False):
    """Ejecuta una orden externa sin teclado y con entorno_ordenes().

    timeout: segundos; si la orden no termina antes, se mata y se lanza
    TiempoAgotado. entrada: texto que recibe por la entrada estándar; sin ella,
    /dev/null (una orden que pregunte no puede quedarse esperando). entorno:
    variables que se añaden a las de entorno_ordenes(). sin_terminal: en una
    sesión nueva, sin la terminal desde la que se ejecuta el programa (ni sus
    señales: con Ctrl+C, la termina quien la espera).

    Devuelve (código, salida, errores). El código es None si la orden no existe.
    """
    extra = ({"input": entrada.encode("utf-8")} if entrada is not None
             else {"stdin": subprocess.DEVNULL})
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           env=entorno_ordenes(entorno), timeout=timeout,
                           start_new_session=sin_terminal, **extra)
    except subprocess.TimeoutExpired:
        raise TiempoAgotado(argv, timeout)
    except OSError:
        return None, "", ""
    return (p.returncode, p.stdout.decode("utf-8", "replace"),
            p.stderr.decode("utf-8", "replace"))


def leer_bytes(ruta):
    """Contenido de un archivo, o None si no existe o no se puede leer."""
    try:
        with open(ruta, "rb") as f:
            return f.read()
    except OSError:
        return None


def ejecutar_visible(argv, cwd=None, salida=True):
    """Ejecuta una orden externa dejando que escriba en la terminal (sus errores
    siempre; su salida, si «salida»), sin teclado y con entorno_ordenes(), como
    las que ci-provision.sh lanza sin capturar (virt-install, qemu-img create,
    wget, cp). Devuelve su código, o 127 si no existe."""
    for flujo in (sys.stdout, sys.stderr):
        flujo.flush()
    try:
        codigo = subprocess.run(argv, stdin=subprocess.DEVNULL, cwd=cwd,
                                stdout=None if salida else subprocess.DEVNULL,
                                env=entorno_ordenes()).returncode
    except OSError:
        codigo = 127
    if codigo != 0:
        # Solo el nombre: los argumentos no hacen falta para saber qué falló
        registrar("%s ha terminado con el código %d" % (os.path.basename(argv[0]), codigo))
    return codigo


def ejecutar_recogiendo_errores(argv):
    """Como ejecutar_visible, pero recoge sus errores en lugar de dejarlos en la
    terminal, para reconocer un fallo concreto: (código, errores). Su salida sí
    va a la terminal. Quien la llama decide si mostrar los errores."""
    for flujo in (sys.stdout, sys.stderr):
        flujo.flush()
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           env=entorno_ordenes())
        codigo, errores = r.returncode, r.stderr.decode("utf-8", "replace")
    except OSError:
        codigo, errores = 127, ""
    if codigo != 0:
        registrar("%s ha terminado con el código %d" % (os.path.basename(argv[0]), codigo))
    return codigo, errores
