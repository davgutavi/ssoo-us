"""tools/instalar.sh: instala ssoo-us (en un directorio temporal, con
DESTINO, sin sudo)."""

import os
import subprocess
import tempfile
import unittest

from comun import RAIZ, SCRIPT, leer, su  # noqa: F401

INSTALAR = os.path.join(RAIZ, "tools", "instalar.sh")


@unittest.skipUnless(os.path.exists("/usr/bin/python3"), "sin /usr/bin/python3")
class TestInstalar(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.destino = self.tmp.name
        for d in ("bin", "sbin"):
            os.mkdir(os.path.join(self.destino, d))

    def tearDown(self):
        self.tmp.cleanup()

    def instalar(self, *argumentos, ssoo_us=None, cwd=None):
        entorno = dict(os.environ, DESTINO=self.destino)
        if ssoo_us:
            entorno["SSOO_US"] = ssoo_us
        p = subprocess.run(["bash", INSTALAR] + list(argumentos), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=entorno, cwd=cwd)
        return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")

    def otro_ssoo_us(self, version):
        """Una copia de ssoo-us con otra línea y, si se da, otra versión."""
        texto = leer(SCRIPT)
        if version:
            texto = texto.replace('VERSION = "%s"' % su.VERSION, 'VERSION = "%s"' % version, 1)
        ruta = os.path.join(self.tmp.name, "ssoo-us")
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(texto + "# otra\n")
        return ruta

    def test_instala_y_actualiza(self):
        for vez, mensaje in ((1, "ssoo-us: (no estaba) → ssoo-us "),
                             (2, "ssoo-us: ya está instalada esta misma versión (ssoo-us ")):
            codigo, salida, errores = self.instalar()
            self.assertEqual(codigo, 0, errores)
            self.assertIn(mensaje, salida)
            ssoo_us = os.path.join(self.destino, "bin", "ssoo-us")
            self.assertEqual(leer(ssoo_us), leer(SCRIPT))
            self.assertEqual(os.stat(ssoo_us).st_mode & 0o777, 0o755)
            # Sin restos de la copia con otro nombre, y nada en sbin
            self.assertEqual(os.listdir(os.path.join(self.destino, "bin")), ["ssoo-us"], vez)
            self.assertEqual(os.listdir(os.path.join(self.destino, "sbin")), [], vez)

    def test_cada_instalacion_con_su_version(self):
        self.instalar()
        # Distinto y con la misma versión: no se instala
        codigo, _, errores = self.instalar(ssoo_us=self.otro_ssoo_us(None))
        self.assertEqual(codigo, 1)
        self.assertIn("Sube VERSION en src/base.py", errores)
        self.assertEqual(leer(os.path.join(self.destino, "bin", "ssoo-us")), leer(SCRIPT))
        # Con otra versión, sí
        codigo, salida, errores = self.instalar(ssoo_us=self.otro_ssoo_us("9.9.9-dev"))
        self.assertEqual(codigo, 0, errores)
        self.assertIn("→ ssoo-us 9.9.9-dev", salida)

    def test_quitar(self):
        self.instalar()
        # ssoo-us-admin lo instala la herramienta de los servidores: no se toca
        admin = os.path.join(self.destino, "sbin", "ssoo-us-admin")
        with open(admin, "w") as f:
            f.write("#!/bin/sh\n")
        codigo, salida, _ = self.instalar("--quitar")
        self.assertEqual(codigo, 0)
        self.assertEqual(os.listdir(os.path.join(self.destino, "bin")), [])
        self.assertEqual(os.listdir(os.path.join(self.destino, "sbin")), ["ssoo-us-admin"])
        self.assertIn("Quitado:", salida)

    def test_sin_permiso(self):
        os.chmod(os.path.join(self.destino, "bin"), 0o555)
        try:
            codigo, _, errores = self.instalar()
        finally:
            os.chmod(os.path.join(self.destino, "bin"), 0o755)
        self.assertEqual(codigo, 1)
        self.assertIn("lánzalo con sudo", errores)

    def trampa(self, carpeta, modulo):
        """Un MODULO.py en CARPETA que, si alguien lo importa, deja una marca."""
        with open(os.path.join(carpeta, modulo + ".py"), "w") as f:
            f.write("open(%r, 'w').close()\n" % os.path.join(self.marcas, modulo))

    def preparar_trampas(self):
        self.marcas = os.path.join(self.tmp.name, "marcas")
        os.mkdir(self.marcas)

    def test_no_carga_modulos_del_directorio_actual(self):
        self.preparar_trampas()
        actual = os.path.join(self.tmp.name, "actual")
        os.mkdir(actual)
        for modulo in ("yaml", "libvirt", "prompt_toolkit", "json"):
            self.trampa(actual, modulo)
        codigo, _, errores = self.instalar(cwd=actual)
        self.assertEqual(codigo, 0, errores)
        self.assertEqual(os.listdir(self.marcas), [])

    def test_no_carga_modulos_de_la_carpeta_de_la_copia(self):
        self.preparar_trampas()
        copia = os.path.join(self.tmp.name, "copia")
        os.mkdir(copia, 0o700)
        ssoo_us = os.path.join(copia, "ssoo-us")
        with open(SCRIPT, "rb") as f, open(ssoo_us, "wb") as g:
            g.write(f.read())
        for modulo in ("json", "yaml", "libvirt", "prompt_toolkit"):
            self.trampa(copia, modulo)
        # Lo ya instalado también se ejecuta (para ver su versión)
        for modulo in ("json", "yaml"):
            self.trampa(os.path.join(self.destino, "bin"), modulo)
        with open(os.path.join(self.destino, "bin", "ssoo-us"), "wb") as g, \
                open(self.otro_ssoo_us("0.0.1"), "rb") as f:
            g.write(f.read())
        codigo, salida, errores = self.instalar(ssoo_us=ssoo_us)
        self.assertEqual(codigo, 0, errores)
        self.assertIn("ssoo-us: ssoo-us 0.0.1 → ssoo-us ", salida)
        self.assertEqual(os.listdir(self.marcas), [])

    def copia_abierta(self, modo_carpeta, modo_fichero):
        copia = os.path.join(self.tmp.name, "copia")
        os.mkdir(copia)
        ssoo_us = os.path.join(copia, "ssoo-us")
        with open(SCRIPT, "rb") as f, open(ssoo_us, "wb") as g:
            g.write(f.read())
        os.chmod(ssoo_us, modo_fichero)
        os.chmod(copia, modo_carpeta)
        return copia, ssoo_us

    def test_no_instala_una_copia_que_otros_pueden_cambiar(self):
        for modo_carpeta, modo_fichero, culpable in (
                (0o777, 0o644, "carpeta"), (0o1777, 0o644, "carpeta"),
                (0o775, 0o644, "carpeta"), (0o757, 0o644, "carpeta"),
                (0o755, 0o666, "fichero"), (0o755, 0o664, "fichero"),
                (0o755, 0o646, "fichero")):
            with self.subTest(carpeta=oct(modo_carpeta), fichero=oct(modo_fichero)):
                copia, ssoo_us = self.copia_abierta(modo_carpeta, modo_fichero)
                try:
                    codigo, salida, errores = self.instalar(ssoo_us=ssoo_us)
                finally:
                    os.chmod(copia, 0o700)
                    os.remove(ssoo_us)
                    os.rmdir(copia)
                self.assertEqual(codigo, 1, salida)
                ruta = copia if culpable == "carpeta" else ssoo_us
                self.assertIn("Otros usuarios pueden modificar %s: no lo instalo." % ruta, errores)
                self.assertIn("mktemp -d" if culpable == "carpeta" else "chmod go-w %s" % ruta,
                              errores)
                self.assertEqual(os.listdir(os.path.join(self.destino, "bin")), [])

    def test_una_copia_cerrada_se_instala(self):
        copia, ssoo_us = self.copia_abierta(0o755, 0o644)
        codigo, _, errores = self.instalar(ssoo_us=ssoo_us)
        self.assertEqual(codigo, 0, errores)

    def test_no_instala_una_copia_de_otro_usuario(self):
        # Sin ser root no se puede cambiar el dueño: se hace pasar por otro
        # usuario quien lanza sudo
        entorno_uid = str(os.getuid() + 1)
        entorno = dict(os.environ, DESTINO=self.destino, SUDO_UID=entorno_uid)
        p = subprocess.run(["bash", INSTALAR], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=entorno)
        if os.getuid() == 0:
            self.skipTest("como root, el dueño (root) siempre vale")
        self.assertEqual(p.returncode, 1)
        self.assertIn("no es tuyo ni de root", p.stderr.decode("utf-8"))
        self.assertEqual(os.listdir(os.path.join(self.destino, "bin")), [])

    def test_argumento_desconocido(self):
        self.assertEqual(self.instalar("--nada")[0], 2)


if __name__ == "__main__":
    unittest.main()
