#!/usr/bin/env python3
"""Genera, con una versión publicada de ssoo-us, lo que deja en el silo una
máquina creada con «provision»: su directorio cloud-init (con IP fija) y su
ficha. Lo usa tests/test_version_anterior.py para comprobar que la versión
actual sigue entendiendo lo que creó la anterior.

    python3 tools/datos_version_anterior.py v1.7.1

Deja los ficheros en tests/datos/VERSION/silo/ (sin el disco: solo importa su
nombre). El alumno es «alu0000» y la clave, una de mentira. Necesita git y la
etiqueta de la versión.
"""

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IP = "192.168.7.20"


def cargar_version(etiqueta, directorio):
    """El ssoo-us de esa etiqueta, cargado como módulo."""
    ruta = os.path.join(directorio, "ssoo-us")
    with open(ruta, "wb") as f:
        f.write(subprocess.run(["git", "-C", RAIZ, "show", "%s:ssoo-us" % etiqueta],
                               check=True, stdout=subprocess.PIPE).stdout)
    cargador = importlib.machinery.SourceFileLoader("ssoo_us_anterior", ruta)
    spec = importlib.util.spec_from_loader("ssoo_us_anterior", cargador)
    modulo = importlib.util.module_from_spec(spec)
    cargador.exec_module(modulo)
    return modulo


def resumen(o):
    print("-------------------------------------------")
    print("Máquina      : alu0000-server1")
    print("IP           : %s (fija)" % IP)


def main(argv):
    if len(argv) != 1 or not argv[0].startswith("v"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    etiqueta = argv[0]
    destino = os.path.join(RAIZ, "tests", "datos", etiqueta, "silo")
    # En la ficha, la orden sale con el nombre del programa, como la del alumno
    sys.argv[0] = "ssoo-us"
    with tempfile.TemporaryDirectory() as tmp:
        su = cargar_version(etiqueta, tmp)
        casa = os.path.join(tmp, "home")
        o = su.Opciones({"HOME": casa})
        o.usuario = "alu0000"
        os.makedirs(o.silo)
        o.argv = ["server1", IP]
        su.analizar_opciones(o, list(o.argv))
        su.validar_opciones(o)
        su.calcular_derivados(o)
        o.pubkey = "ssh-ed25519 AAAAC3Nza alu0000@portatil"
        o.red = su.RedIPv4("alu0000-red", "192.168.7.1", 24,
                           [("192.168.7.128", "192.168.7.254")])
        su.generar_cloudinit(o, "alu0000-server1", "server1", IP, "normal")
        su.con_ficha(o, [(su.ruta_ficha(o, "server1"), "de la máquina alu0000-server1")],
                     resumen)
        if os.path.isdir(destino):
            print("Ya existe %s: muévelo antes si quieres regenerarlo." % destino,
                  file=sys.stderr)
            return 1
        shutil.copytree(o.silo, destino)
    print("Generado: %s" % destino)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
