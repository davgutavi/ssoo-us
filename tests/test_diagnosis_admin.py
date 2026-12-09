"""tools/ssoo-us-admin: argumentos, silos y máquinas del alumno, directorio,
la orden para elevar con sudo y el lanzamiento de diagnosis sin terminal. No
ejecuta sudo: se comprueba la orden que se lanzaría."""

import ast
import importlib.machinery
import importlib.util
import io
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

import comun_diagnosis as comun  # noqa: F401  (prepara sys.dont_write_bytecode)
import falso_libvirt as fl

ADMIN = os.path.join(comun.RAIZ, "tools", "ssoo-us-admin")
UVUS = comun.UVUS


def cargar_admin():
    cargador = importlib.machinery.SourceFileLoader("ssoo_us_admin", ADMIN)
    spec = importlib.util.spec_from_loader("ssoo_us_admin", cargador)
    modulo = importlib.util.module_from_spec(spec)
    cargador.exec_module(modulo)
    return modulo


adm = cargar_admin()


class TestArgumentos(unittest.TestCase):
    def test_ayuda(self):
        self.assertEqual(adm.analizar_argumentos([]), ("ayuda",))
        self.assertEqual(adm.analizar_argumentos(["--ayuda"]), ("ayuda",))

    def test_sin_actualizar(self):
        # ssoo-us se instala en el servidor: ya no se descarga
        with self.assertRaises(adm.ErrorDeUso):
            adm.analizar_argumentos(["--actualizar"])

    def test_alumno_y_resto_tal_cual(self):
        self.assertEqual(adm.analizar_argumentos([UVUS, "server2", "--acceso", "--ip", "1.2.3.4"]),
                         (UVUS, None, ["server2", "--acceso", "--ip", "1.2.3.4"]))

    def test_dir(self):
        self.assertEqual(adm.analizar_argumentos([UVUS, "--dir", "/x/y", "1"]),
                         (UVUS, "/x/y", ["1"]))
        with self.assertRaises(adm.ErrorDeUso):
            adm.analizar_argumentos([UVUS, "--dir"])

    def test_uvus_obligatorio_y_valido(self):
        for malo in (["--antes"], ["Alu 0"], ["alu;rm"], ["../x"]):
            with self.assertRaises(adm.ErrorDeUso, msg=malo):
                adm.analizar_argumentos(malo)


class TestLibvirt(unittest.TestCase):
    def conexion(self):
        home = "/home/" + UVUS
        return fl.Conexion(
            silos=[fl.Silo(UVUS + "-imagenesMV", home + "/imagenesMV"),
                   fl.Silo("imagenesMV-2", home + "/descargas", activo=False),
                   fl.Silo("alu0001-imagenesMV", "/home/alu0001/imagenesMV"),
                   fl.Silo("default", "/var/lib/libvirt/images")],
            dominios=[fl.Dominio(UVUS + "-server1", activo=True),
                      fl.Dominio(UVUS + "-server2"),
                      fl.Dominio("alu0001-server1", activo=True),
                      fl.Dominio("oautoconsole")])

    def test_silos_por_nombre_y_por_ruta(self):
        silos = adm.silos_del_alumno(self.conexion(), UVUS, "/home/" + UVUS)
        self.assertEqual(silos, [
            (UVUS + "-imagenesMV", "/home/%s/imagenesMV" % UVUS, True),
            ("imagenesMV-2", "/home/%s/descargas" % UVUS, False)])

    def test_no_confunde_un_home_con_otro_que_empieza_igual(self):
        conn = fl.Conexion(silos=[fl.Silo("x", "/home/%s1/imagenesMV" % UVUS)])
        self.assertEqual(adm.silos_del_alumno(conn, UVUS, "/home/" + UVUS), [])

    def test_maquinas(self):
        self.assertEqual(adm.maquinas_del_alumno(self.conexion(), UVUS),
                         [(UVUS + "-server1", True), (UVUS + "-server2", False)])


class TestDirectorio(unittest.TestCase):
    home = "/home/" + UVUS

    def elegir(self, silos, existen):
        return adm.elegir_directorio(UVUS, self.home, silos, existe=lambda r: r in existen)

    def test_su_silo_primero(self):
        silos = [(UVUS + "-imagenesMV", "/home/%s/imagenesMVl" % UVUS, True)]
        self.assertEqual(self.elegir(silos, {"/home/%s/imagenesMVl" % UVUS,
                                             self.home + "/imagenesMV"}),
                         "/home/%s/imagenesMVl" % UVUS)

    def test_sin_silo_con_su_nombre_imagenesMV(self):
        silos = [("imagenesMV-2", self.home + "/otro", True)]
        self.assertEqual(self.elegir(silos, {self.home + "/imagenesMV", self.home + "/otro"}),
                         self.home + "/imagenesMV")

    def test_su_unico_silo(self):
        silos = [("imagenesMV", self.home + "/vms", True)]
        self.assertEqual(self.elegir(silos, {self.home + "/vms"}), self.home + "/vms")

    def test_si_no_su_home(self):
        silos = [("a", self.home + "/a", True), ("b", self.home + "/b", True)]
        self.assertEqual(self.elegir(silos, {self.home + "/a", self.home + "/b"}), self.home)
        self.assertEqual(self.elegir([], set()), self.home)


def lanzador_con(python):
    """El lanzador con otro intérprete en lugar de /usr/bin/python3."""
    assert "exec /usr/bin/python3 -I " in adm.LANZADOR, adm.LANZADOR
    return adm.LANZADOR.replace("/usr/bin/python3", shlex.quote(python))


class TestOrden(unittest.TestCase):
    def test_orden_para_elevar(self):
        orden = adm.orden_elevar("/usr/local/sbin/ssoo-us-admin", "/usr/local/bin/ssoo-us",
                                 [UVUS, "server1", "--acceso"])
        self.assertEqual(orden, ["sudo", "--", "/usr/bin/python3", "-I",
                                 "/usr/local/sbin/ssoo-us-admin",
                                 "--programa", "/usr/local/bin/ssoo-us",
                                 UVUS, "server1", "--acceso"])

    def test_orden_del_alumno(self):
        orden = adm.orden_alumno("/home/alu0000/imagenesMV", ["server1", "--acceso"],
                                 "/usr/local/bin/ssoo-us")
        self.assertEqual(orden, ["/bin/bash", "-c", adm.LANZADOR, "/usr/local/bin/ssoo-us",
                                 "/home/alu0000/imagenesMV", "server1", "--acceso"])

    def test_entorno_del_alumno(self):
        usuario = mock.Mock(pw_name=UVUS, pw_dir="/home/" + UVUS, pw_shell="/bin/bash")
        self.assertEqual(adm.entorno_del_alumno(usuario, "es_ES.UTF-8"), {
            "HOME": "/home/" + UVUS, "USER": UVUS, "LOGNAME": UVUS, "SHELL": "/bin/bash",
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "LANG": "es_ES.UTF-8"})

    def test_el_lanzador_entra_en_el_directorio_y_pasa_los_argumentos(self):
        # El lanzador, sin sudo y con un programa de prueba en lugar de ssoo-us
        with tempfile.TemporaryDirectory() as d:
            prueba = os.path.join(d, "prueba.py")
            with open(prueba, "w") as f:
                f.write("import os, sys; print(os.getcwd()); print(sys.argv[1:])\n")
            lanzador = lanzador_con(sys.executable)
            r = subprocess.run(["/bin/bash", "-c", lanzador, prueba, d, "a b", "--x"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
            salida = r.stdout.decode().splitlines()
            self.assertEqual(os.path.realpath(salida[0]), os.path.realpath(d))
            self.assertEqual(salida[1], "['diagnosis', 'a b', '--x']")

    def test_python_no_carga_lo_que_deja_el_alumno_en_su_cuenta(self):
        # Con el intérprete de base: el del entorno virtual no usa los
        # paquetes de usuario, y la prueba no diría nada
        python = getattr(sys, "_base_executable", None) or sys.executable
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as d:
            entorno = {k: v for k, v in os.environ.items()
                       if not k.startswith("PYTHON") and k != "VIRTUAL_ENV"}
            entorno["HOME"] = home
            r = subprocess.run([python, "-c", "import site; print(site.ENABLE_USER_SITE); "
                                "print(site.getusersitepackages())"],
                               env=entorno, stdout=subprocess.PIPE, check=True)
            activo, paquetes = r.stdout.decode().splitlines()
            if activo != "True":
                self.skipTest("%s no usa paquetes de usuario" % python)
            os.makedirs(paquetes)
            marcas = [os.path.join(home, "usercustomize"), os.path.join(home, "pth")]
            with open(os.path.join(paquetes, "usercustomize.py"), "w") as f:
                f.write("open(%r, 'w').close()\n" % marcas[0])
            with open(os.path.join(paquetes, "alumno.pth"), "w") as f:
                f.write("import os; open(%r, 'w').close()\n" % marcas[1])
            prueba = os.path.join(d, "prueba.py")
            with open(prueba, "w") as f:
                f.write("print('revisado')\n")
            lanzador = lanzador_con(python)
            r = subprocess.run(["/bin/bash", "-c", lanzador, prueba, home], env=entorno,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
            self.assertEqual(r.stdout.decode(), "revisado\n")
            for marca in marcas:
                self.assertFalse(os.path.exists(marca), "se ha ejecutado %s" % marca)

    def test_sin_root_se_relanza_con_sudo_como_root(self):
        usuario = mock.Mock(pw_name=UVUS, pw_dir="/home/" + UVUS, pw_shell="/bin/bash")
        with mock.patch.dict(os.environ, {"SSOO_US": comun.SCRIPT}), \
                mock.patch.object(adm.pwd, "getpwnam", return_value=usuario), \
                mock.patch.object(adm.os, "geteuid", return_value=1000), \
                mock.patch.object(adm.os, "execvp", side_effect=SystemExit(0)) as execvp, \
                mock.patch.object(adm, "lanzar") as lanzar, \
                mock.patch.object(adm, "abrir_libvirt") as libvirt:
            with self.assertRaises(SystemExit):
                adm.main([UVUS, "server1"])
        execvp.assert_called_once_with("sudo", adm.orden_elevar(
            os.path.abspath(ADMIN), comun.SCRIPT, [UVUS, "server1"]))
        lanzar.assert_not_called()
        libvirt.assert_not_called()

    def test_como_root_lanza_diagnosis_como_el_alumno(self):
        conn = fl.Conexion(silos=[fl.Silo(UVUS + "-imagenesMV", "/no/existe")],
                           dominios=[fl.Dominio(UVUS + "-server1\x1b]52;c;QUJD\x07")])
        usuario = mock.Mock(pw_name=UVUS, pw_dir="/home/" + UVUS, pw_shell="/bin/bash")
        with fl.instalado(conn), \
                mock.patch.object(adm.pwd, "getpwnam", return_value=usuario), \
                mock.patch.object(adm.os, "geteuid", return_value=0), \
                mock.patch.object(adm.os, "execvp") as execvp, \
                mock.patch.object(adm, "lanzar", return_value=1) as lanzar, \
                redirect_stdout(io.StringIO()) as salida:
            # --programa: el ssoo-us que eligió el profesor antes de elevar
            codigo = adm.main(["--programa", comun.SCRIPT, UVUS, "server1"])
        self.assertEqual(codigo, 1)
        execvp.assert_not_called()
        orden, entorno, preparar = lanzar.call_args[0]
        self.assertEqual(orden, adm.orden_alumno("/home/" + UVUS, ["server1"], comun.SCRIPT))
        self.assertEqual(entorno["HOME"], "/home/" + UVUS)
        self.assertEqual(entorno["USER"], UVUS)
        self.assertTrue(callable(preparar))
        self.assertIn("Alumno: %s" % UVUS, salida.getvalue())
        # Los nombres que vienen de libvirt, sin caracteres de control
        self.assertIn(UVUS + "-server1]52;c;QUJD (apagada)", salida.getvalue())
        self.assertNotIn("\x1b", salida.getvalue())
        self.assertTrue(conn.cerrada)


    def test_que_ssoo_us_usa(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "ssoo-us")
            with open(ruta, "w") as f:
                f.write("#!/usr/bin/python3\n")
            os.chmod(ruta, 0o755)
            with mock.patch.dict(os.environ, {"SSOO_US": "/otro/ssoo-us", "PATH": d}):
                self.assertEqual(adm.programa(), "/otro/ssoo-us")
            with mock.patch.dict(os.environ, {"PATH": d}):
                os.environ.pop("SSOO_US", None)
                self.assertEqual(adm.programa(), ruta)
            with mock.patch.dict(os.environ, {"PATH": "/no/existe"}):
                os.environ.pop("SSOO_US", None)
                self.assertEqual(adm.programa(), "/usr/local/bin/ssoo-us")

    def test_sin_ssoo_us_instalado(self):
        usuario = mock.Mock(pw_dir="/home/" + UVUS)
        errores = io.StringIO()
        with mock.patch.dict(os.environ, {"SSOO_US": "/no/existe/ssoo-us"}), \
                mock.patch.object(adm.pwd, "getpwnam", return_value=usuario), \
                mock.patch.object(adm.os, "execvp") as execvp, \
                mock.patch.object(adm, "lanzar") as lanzar, \
                mock.patch("sys.stderr", errores):
            self.assertEqual(adm.main([UVUS]), 2)
        execvp.assert_not_called()
        lanzar.assert_not_called()
        self.assertIn("tools/instalar.sh", errores.getvalue())

    def test_usuario_inexistente(self):
        # Sin pedir la contraseña de sudo
        with mock.patch.object(adm.pwd, "getpwnam", side_effect=KeyError), \
                mock.patch.object(adm.os, "execvp") as execvp, \
                mock.patch.object(adm, "lanzar") as lanzar, \
                redirect_stdout(io.StringIO()), \
                mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(adm.main(["alu9999"]), 2)
        execvp.assert_not_called()
        lanzar.assert_not_called()


class TestLanzar(unittest.TestCase):
    """lanzar(), con el usuario de los tests: el cambio de usuario solo se
    puede hacer como root (se prueba en una máquina virtual)."""

    def lanzar(self, codigo, salida=None):
        with tempfile.TemporaryDirectory() as d:
            prueba = os.path.join(d, "prueba.py")
            with open(prueba, "w") as f:
                f.write(codigo)
            salida = salida or io.StringIO()
            r = adm.lanzar([sys.executable, prueba], dict(os.environ),
                           adm.preparar_hijo(None), salida)
            return r, salida.getvalue()

    def test_sin_terminal_sin_teclado_y_en_otra_sesion(self):
        r, salida = self.lanzar(
            "import os, sys\n"
            "print('sesion propia', os.getsid(0) == os.getpid())\n"
            "print('sesion del padre', os.getsid(0) == %d)\n"
            "try:\n"
            "    os.open('/dev/tty', os.O_RDWR); print('tty sí')\n"
            "except OSError:\n"
            "    print('tty no')\n"
            "print('entrada', repr(sys.stdin.read()))\n"
            "print('terminal en 0-2', [os.isatty(n) for n in range(3)])\n" % os.getsid(0))
        self.assertEqual(r, 0)
        self.assertEqual(salida.splitlines(), [
            "sesion propia True", "sesion del padre False", "tty no", "entrada ''",
            "terminal en 0-2 [False, False, False]"])

    def test_la_salida_llega_sin_caracteres_de_control(self):
        r, salida = self.lanzar(
            "import sys\n"
            "sys.stdout.write('\\x1b]52;c;QUJD\\x07hola\\r\\n\\x1b[31mrojo\\x1b[0m\\tfin\\n')\n"
            "sys.stdout.flush()\n"
            "sys.stderr.write('error\\x9b2J\\n')\n")
        self.assertEqual(r, 0)
        self.assertEqual(salida, "]52;c;QUJDhola\n[31mrojo[0m\tfin\nerror2J\n")

    def test_el_codigo_es_el_del_hijo(self):
        self.assertEqual(self.lanzar("raise SystemExit(3)\n")[0], 3)

    def test_al_interrumpir_mata_al_hijo_y_a_los_suyos(self):
        with tempfile.TemporaryDirectory() as d:
            pids = os.path.join(d, "pids")
            codigo = ("import os, subprocess, sys, time\n"
                      "nieto = subprocess.Popen(['sleep', '30'])\n"
                      "open(%r, 'w').write('%%d %%d' %% (os.getpid(), nieto.pid))\n"
                      "print('listo', flush=True)\n"
                      "time.sleep(30)\n" % pids)

            class Salida(io.StringIO):
                # Cuando el hijo avisa de que está listo, llega Ctrl+C
                def write(self, texto):
                    super().write(texto)
                    if "listo" in texto:
                        raise KeyboardInterrupt

            r, _ = self.lanzar(codigo, Salida())
            hijo, nieto = (int(x) for x in open(pids).read().split())
        self.assertEqual(r, 130)
        for pid in (hijo, nieto):
            for _ in range(50):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                self.fail("el proceso %d sigue vivo" % pid)


class TestCompatibilidad(unittest.TestCase):
    def test_python_3_8(self):
        with open(ADMIN, encoding="utf-8") as f:
            ast.parse(f.read(), feature_version=(3, 8))

    def test_ejecutable(self):
        self.assertTrue(os.access(ADMIN, os.X_OK))


if __name__ == "__main__":
    unittest.main()
