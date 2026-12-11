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
        # Con addCleanup: se borra después de devolver los permisos (copia())
        self.addCleanup(self.tmp.cleanup)
        self.destino = self.tmp.name
        for d in ("bin", "sbin"):
            os.mkdir(os.path.join(self.destino, d))
        self.marcas = os.path.join(self.tmp.name, "marcas")
        os.mkdir(self.marcas)

    def instalar(self, *argumentos, ssoo_us=None, cwd=None, instalador=INSTALAR, **entorno):
        """Lanza el instalador (sin sudo). ENTORNO, variables de más."""
        entorno = dict(os.environ, DESTINO=self.destino, **entorno)
        if ssoo_us:
            entorno["SSOO_US"] = ssoo_us
        p = subprocess.run(["bash", instalador] + list(argumentos), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=entorno, cwd=cwd)
        return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")

    def no_instalado(self):
        self.assertEqual(os.listdir(os.path.join(self.destino, "bin")), [])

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

    def trampa(self, carpeta, modulo, donde):
        """Un MODULO.py en CARPETA que, si alguien lo importa, deja la marca
        MODULO-DONDE."""
        with open(os.path.join(carpeta, modulo + ".py"), "w", encoding="utf-8") as f:
            f.write("open(%r, 'w').close()\n" % os.path.join(self.marcas, modulo + "-" + donde))

    def copia(self, carpeta, modo_carpeta=0o700, modo_fichero=0o755, instalador=False):
        """Copia ssoo-us (y, si se pide, tools/instalar.sh) en CARPETA, con esos
        permisos. Devuelve la ruta de ssoo-us."""
        os.mkdir(carpeta)
        ssoo_us = os.path.join(carpeta, "ssoo-us")
        with open(SCRIPT, "rb") as f, open(ssoo_us, "wb") as g:
            g.write(f.read())
        os.chmod(ssoo_us, modo_fichero)
        if instalador:
            os.mkdir(os.path.join(carpeta, "tools"))
            with open(INSTALAR, "rb") as f, open(self.instalador_de(carpeta), "wb") as g:
                g.write(f.read())
            os.chmod(self.instalador_de(carpeta), 0o755)
            os.chmod(os.path.join(carpeta, "tools"), 0o755)
        os.chmod(carpeta, modo_carpeta)
        self.addCleanup(os.chmod, carpeta, 0o700)
        return ssoo_us

    @staticmethod
    def instalador_de(carpeta):
        return os.path.join(carpeta, "tools", "instalar.sh")

    def test_no_carga_modulos_del_directorio_actual(self):
        actual = os.path.join(self.tmp.name, "actual")
        os.mkdir(actual)
        for modulo in ("yaml", "libvirt", "prompt_toolkit", "json"):
            self.trampa(actual, modulo, "actual")
        codigo, _, errores = self.instalar(cwd=actual)
        self.assertEqual(codigo, 0, errores)
        self.assertEqual(os.listdir(self.marcas), [])

    def test_no_carga_modulos_de_la_carpeta_de_la_copia(self):
        copia = os.path.join(self.tmp.name, "copia")
        ssoo_us = self.copia(copia)
        for modulo in ("json", "yaml", "libvirt", "prompt_toolkit"):
            self.trampa(copia, modulo, "copia")
        # Lo ya instalado también se ejecuta (para ver su versión)
        for modulo in ("json", "yaml"):
            self.trampa(os.path.join(self.destino, "bin"), modulo, "instalado")
        with open(os.path.join(self.destino, "bin", "ssoo-us"), "wb") as g, \
                open(self.otro_ssoo_us("0.0.1"), "rb") as f:
            g.write(f.read())
        codigo, salida, errores = self.instalar(ssoo_us=ssoo_us)
        self.assertEqual(codigo, 0, errores)
        self.assertIn("ssoo-us: ssoo-us 0.0.1 → ssoo-us ", salida)
        self.assertEqual(os.listdir(self.marcas), [])

    def test_no_instala_una_copia_que_otros_pueden_cambiar(self):
        for n, (modo_carpeta, modo_fichero, culpable) in enumerate((
                (0o777, 0o644, "carpeta"), (0o1777, 0o644, "carpeta"),
                (0o775, 0o644, "carpeta"), (0o757, 0o644, "carpeta"),
                (0o755, 0o666, "fichero"), (0o755, 0o664, "fichero"),
                (0o755, 0o646, "fichero"))):
            with self.subTest(carpeta=oct(modo_carpeta), fichero=oct(modo_fichero)):
                copia = os.path.join(self.tmp.name, "copia%d" % n)
                ssoo_us = self.copia(copia, modo_carpeta, modo_fichero)
                codigo, salida, errores = self.instalar(ssoo_us=ssoo_us)
                self.assertEqual(codigo, 1, salida)
                ruta = copia if culpable == "carpeta" else ssoo_us
                self.assertIn("Otros usuarios pueden modificar %s: no lo instalo." % ruta, errores)
                self.assertIn("mktemp -d" if culpable == "carpeta" else "chmod go-w %s" % ruta,
                              errores)
                self.no_instalado()

    def test_no_ejecuta_un_instalador_que_otros_pueden_cambiar(self):
        # sudo ejecuta tools/instalar.sh como root: tampoco puede estar abierto
        for n, culpable in enumerate(("tools", "instalar.sh")):
            with self.subTest(culpable=culpable):
                copia = os.path.join(self.tmp.name, "copia%d" % n)
                ssoo_us = self.copia(copia, 0o755, 0o755, instalador=True)
                instalador = self.instalador_de(copia)
                ruta = os.path.dirname(instalador) if culpable == "tools" else instalador
                os.chmod(ruta, 0o775)
                codigo, _, errores = self.instalar(ssoo_us=ssoo_us, instalador=instalador)
                self.assertEqual(codigo, 1)
                self.assertIn("Otros usuarios pueden modificar %s: no lo instalo." % ruta, errores)
                self.no_instalado()

    def test_una_copia_cerrada_se_instala(self):
        # Como la deja instalar-en-servidores.sh: mktemp -d, tools con 700 y
        # los ficheros con 755
        copia = os.path.join(self.tmp.name, "copia")
        ssoo_us = self.copia(copia, 0o700, 0o755, instalador=True)
        os.chmod(os.path.join(copia, "tools"), 0o700)
        codigo, _, errores = self.instalar(ssoo_us=ssoo_us, instalador=self.instalador_de(copia))
        self.assertEqual(codigo, 0, errores)

    def test_una_ruta_relativa_que_empieza_por_guion(self):
        self.copia(os.path.join(self.tmp.name, "-copia"))
        codigo, _, errores = self.instalar(ssoo_us="-copia/ssoo-us", cwd=self.tmp.name)
        self.assertEqual(codigo, 0, errores)

    def test_no_instala_enlaces_simbolicos(self):
        copia = os.path.join(self.tmp.name, "copia")
        ssoo_us = self.copia(copia)
        enlaces = os.path.join(self.tmp.name, "enlaces")
        os.mkdir(enlaces, 0o700)
        al_fichero = os.path.join(enlaces, "ssoo-us")
        os.symlink(ssoo_us, al_fichero)
        a_la_carpeta = os.path.join(self.tmp.name, "carpeta-enlace")
        os.symlink(copia, a_la_carpeta)
        for ruta, enlace in ((al_fichero, al_fichero),
                             (os.path.join(a_la_carpeta, "ssoo-us"), a_la_carpeta)):
            with self.subTest(enlace=enlace):
                codigo, _, errores = self.instalar(ssoo_us=ruta)
                self.assertEqual(codigo, 1)
                self.assertIn("%s es un enlace simbólico: no lo instalo." % enlace, errores)
                self.no_instalado()

    def test_no_instala_una_copia_de_otro_usuario(self):
        if os.getuid() == 0:
            self.skipTest("como root, el dueño (root) siempre vale")
        # Sin ser root no se puede cambiar el dueño: se hace pasar por otro
        # usuario a quien lanza sudo
        codigo, _, errores = self.instalar(SUDO_UID=str(os.getuid() + 1))
        self.assertEqual(codigo, 1)
        self.assertIn("no es de root ni de quien lanza el instalador: no lo instalo.", errores)
        self.no_instalado()

    def test_si_no_se_puede_comprobar_no_se_instala(self):
        falso = os.path.join(self.tmp.name, "falso")
        os.mkdir(falso)
        with open(os.path.join(falso, "find"), "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(falso, "find"), 0o755)
        codigo, _, errores = self.instalar(PATH=falso + os.pathsep + os.environ["PATH"])
        self.assertEqual(codigo, 1)
        self.assertIn("No se pueden comprobar los permisos de", errores)
        self.no_instalado()

    def test_argumento_desconocido(self):
        self.assertEqual(self.instalar("--nada")[0], 2)


if __name__ == "__main__":
    unittest.main()
