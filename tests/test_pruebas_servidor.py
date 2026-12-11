"""La batería de pruebas de diagnosis en el servidor
(tools/pruebas-servidor-diagnosis.sh) y la preparación de su cuenta
(tools/preparar-cuenta-prueba.sh): solo se ejecuta en la cuenta de pruebas y
no elimina nada que no haya creado.
Con órdenes simuladas (virsh, qemu-img) que apuntan lo que se les pide, en un
HOME temporal."""

import os
import subprocess
import tempfile
import unittest

from comun import RAIZ

TOOLS = os.path.join(RAIZ, "tools")
DIAGNOSIS = os.path.join(TOOLS, "pruebas-servidor-diagnosis.sh")
PREPARAR = os.path.join(TOOLS, "preparar-cuenta-prueba.sh")
MARCA = ".ssoo-us-cuenta-de-pruebas"
BASE = "noble-server-cloudimg-amd64.img"
# Como lo ve el script (id -un), no por LOGNAME o USER
USUARIO = subprocess.run(["id", "-un"], stdout=subprocess.PIPE, check=True).stdout.decode().strip()
# Lo que puede tardar cada ejecución: con el código correcto, nada (todas paran
# antes de empezar)
LIMITE = int(os.environ.get("SSOO_US_PRUEBAS_LIMITE") or 120)

# virsh simulado: apunta cada orden en FALSO_LOG; existen los dominios, silos y
# redes de FALSO_EXISTEN
VIRSH = r'''#!/bin/bash
echo "virsh $*" >> "$FALSO_LOG"
args=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        -q) shift ;;
        -c) shift 2 ;;
        *) args+=("$1"); shift ;;
    esac
done
set -- "${args[@]}"
existe() { [[ " $FALSO_EXISTEN " == *" $1 "* ]]; }
case "$1" in
    pool-info|dominfo|net-info) existe "$2" && echo "Active: yes" ;;
    net-dumpxml) echo "<ip address='192.168.200.1' netmask='255.255.255.0'>"
                 echo "<range start='192.168.200.128' end='192.168.200.254'/>" ;;
    *) exit 0 ;;
esac
'''
ANOTA = '''#!/bin/bash
echo "$(basename "$0") $*" >> "$FALSO_LOG"
'''
# mktemp es lo primero que hace la batería después de las comprobaciones: si
# llega ahí, se anota y se para en seco (su grupo de procesos entero, sin
# limpiar nada), para que una batería que no se detiene no siga con órdenes de
# verdad (ssh, el ssoo-us real)
MKTEMP = '''#!/bin/bash
echo "mktemp: ha pasado las comprobaciones" >> "$FALSO_LOG"
kill -KILL 0
'''


class Base(unittest.TestCase):

    def setUp(self):
        self.nuevo()

    def nuevo(self):
        """Una cuenta nueva: HOME, silo y órdenes simuladas. Cada caso empieza con
        la suya, para que uno que falla no ensucie los siguientes."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.home = os.path.join(self.tmp, "home")
        self.silo = os.path.join(self.home, "imagenesMV")
        os.makedirs(self.silo)
        self.bin = os.path.join(self.tmp, "bin")
        os.mkdir(self.bin)
        for nombre, texto in (("virsh", VIRSH), ("qemu-img", ANOTA), ("virt-install", ANOTA),
                              ("wget", ANOTA), ("ssh", ANOTA), ("mktemp", MKTEMP)):
            ruta = os.path.join(self.bin, nombre)
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(texto)
            os.chmod(ruta, 0o755)
        self.log = os.path.join(self.tmp, "ordenes.log")
        # Lo que hay en el silo antes de empezar
        self.silo_antes = {}
        for nombre in (BASE, "user-data", "meta-data", "network-config", "server1.qcow2",
                       "server2.qcow2", "lab.qcow2"):
            with open(os.path.join(self.silo, nombre), "w", encoding="utf-8") as f:
                f.write("de antes: %s\n" % nombre)
            self.silo_antes[nombre] = "de antes: %s\n" % nombre

    def marcar(self):
        with open(os.path.join(self.home, MARCA), "w", encoding="utf-8"):
            pass

    def lanzar(self, script, *argumentos, existen=()):
        existen = ("%s-imagenesMV" % USUARIO, "%s-red" % USUARIO) + tuple(existen)
        entorno = dict(os.environ, HOME=self.home, FALSO_LOG=self.log,
                       FALSO_EXISTEN=" ".join(existen),
                       PATH=self.bin + os.pathsep + os.environ["PATH"])
        try:
            p = subprocess.run(["bash", script] + list(argumentos), stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=entorno,
                               cwd=self.home, timeout=LIMITE, start_new_session=True,
                               check=False)
        except subprocess.TimeoutExpired:
            self.fail("%s %s no ha terminado" % (os.path.basename(script), argumentos))
        return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")

    def ordenes(self):
        try:
            with open(self.log, encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def nada_tocado(self):
        ordenes = self.ordenes()
        for orden in ("ha pasado las comprobaciones", "destroy", "undefine", "pool-destroy",
                      "virt-install", "qemu-img create"):
            self.assertNotIn(orden, ordenes)
        actual = {}
        for nombre in os.listdir(self.silo):
            with open(os.path.join(self.silo, nombre), encoding="utf-8") as f:
                actual[nombre] = f.read()
        self.assertEqual(actual, self.silo_antes)


class TestBateriaDiagnosis(Base):

    def test_sin_la_marca_no_hace_nada(self):
        for fase in "abcde":
            with self.subTest(fase=fase):
                self.nuevo()
                codigo, _, errores = self.lanzar(DIAGNOSIS, fase)
                self.assertEqual(codigo, 1)
                self.assertIn("no es la cuenta de pruebas", errores)
                self.assertIn("Si es la de pruebas, lanza antes con ella "
                              "preparar-cuenta-prueba.sh", " ".join(errores.split()))
                self.nada_tocado()

    def test_con_una_maquina_de_la_bateria_no_elimina_nada(self):
        # Una máquina de una ejecución anterior (conservada o a medias): se
        # dice cuál y no se toca, en cualquier fase
        for fase in "abcde":
            for maquina in ("server1", "server2", "lab"):
                with self.subTest(fase=fase, maquina=maquina):
                    self.nuevo()
                    self.marcar()
                    codigo, _, errores = self.lanzar(DIAGNOSIS, fase,
                                                     existen=["%s-%s" % (USUARIO, maquina)])
                    self.assertEqual(codigo, 1, errores)
                    self.assertIn("Ya existe la máquina %s-%s" % (USUARIO, maquina), errores)
                    self.nada_tocado()

    def test_con_el_silo_b9_no_elimina_nada(self):
        self.marcar()
        codigo, _, errores = self.lanzar(DIAGNOSIS, "e", existen=["%s-b9" % USUARIO])
        self.assertEqual(codigo, 1, errores)
        self.assertIn("Ya existe el silo %s-b9" % USUARIO, errores)
        self.nada_tocado()

    def test_fase_desconocida(self):
        self.marcar()
        codigo, _, errores = self.lanzar(DIAGNOSIS, "x")
        self.assertEqual(codigo, 2)
        self.assertIn("Fase desconocida: x", errores)
        self.nada_tocado()


class TestPrepararCuenta(Base):

    def test_deja_la_marca(self):
        codigo, salida, errores = self.lanzar(PREPARAR)
        self.assertEqual(codigo, 0, errores)
        self.assertTrue(os.path.isfile(os.path.join(self.home, MARCA)))
        self.assertIn("Cuenta marcada como de pruebas", salida)
        # --quitar no la borra (no borra ningún archivo)
        codigo, _, errores = self.lanzar(PREPARAR, "--quitar")
        self.assertEqual(codigo, 0, errores)
        self.assertTrue(os.path.isfile(os.path.join(self.home, MARCA)))


if __name__ == "__main__":
    unittest.main()
