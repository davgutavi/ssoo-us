"""provision en segundo plano: virsh se ejecuta sin terminal. Si el usuario no es
root y hay terminal, virsh lanza pkttyagent, que la toca; en segundo plano, el
sistema detiene entonces a pkttyagent, a virsh y a ssoo-us, sin ningún mensaje."""

import os
import pty
import signal
import stat
import sys
import tempfile
import time
import unittest
from unittest import mock

from comun import SCRIPT, su

# Como virsh con pkttyagent: si puede abrir la terminal, cambia sus ajustes
VIRSH = """#!%s
import os, termios
try:
    fd = os.open("/dev/tty", os.O_RDWR)
except OSError:
    pass
else:
    termios.tcsetattr(fd, termios.TCSADRAIN, termios.tcgetattr(fd))
print(os.getsid(0))
""" % sys.executable


class TestSegundoPlano(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin = os.path.join(tmp.name, "bin")
        self.home = os.path.join(tmp.name, "home")
        os.makedirs(self.bin)
        os.makedirs(os.path.join(self.home, "imagenesMV"))
        for orden, texto in (("virsh", VIRSH), ("qemu-img", "#!/bin/sh\n"),
                             ("virt-install", "#!/bin/sh\n")):
            ruta = os.path.join(self.bin, orden)
            with open(ruta, "w") as f:
                f.write(texto)
            os.chmod(ruta, stat.S_IRWXU)
        self.entorno = dict(os.environ, HOME=self.home,
                            PATH=self.bin + os.pathsep + os.environ["PATH"])

    def test_virsh_va_en_una_sesion_propia(self):
        with mock.patch.dict(os.environ, self.entorno):
            codigo, salida, _ = su.virsh("list")
        self.assertEqual(codigo, 0)
        self.assertNotEqual(int(salida), os.getsid(0))

    def test_listar_en_segundo_plano_termina(self):
        pid, fd = pty.fork()
        if pid == 0:        # la shell del alumno, con su terminal
            os._exit(self.lanzar_en_segundo_plano())
        salida = b""
        while True:
            try:
                datos = os.read(fd, 4096)
            except OSError:         # en Linux, así se cierra la terminal
                break
            if not datos:
                break
            salida += datos
        os.close(fd)
        codigo = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
        self.assertEqual(codigo, 0, salida.decode("utf-8", "replace"))

    def lanzar_en_segundo_plano(self):
        """«ssoo-us provision --listar &» en una shell. 0 si termina bien, 1 si
        falla, 2 si se queda detenido y 3 si no termina."""
        hijo = os.fork()
        if hijo == 0:
            os.setpgid(0, 0)
            os.execve(sys.executable, [sys.executable, SCRIPT, "provision", "--listar"],
                      self.entorno)
        resultado = 3
        limite = time.monotonic() + 30
        while time.monotonic() < limite:
            terminado, estado = os.waitpid(hijo, os.WNOHANG | os.WUNTRACED)
            if terminado and os.WIFSTOPPED(estado):
                resultado = 2
                break
            if terminado:
                return 0 if estado == 0 else 1
            time.sleep(0.05)
        os.killpg(hijo, signal.SIGKILL)
        os.waitpid(hijo, 0)
        return resultado


if __name__ == "__main__":
    unittest.main()
