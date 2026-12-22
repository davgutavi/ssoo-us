"""provision, fase 5: --listar, --eliminar y --eliminar-todo (libvirt simulado)."""

import contextlib
import io
import os
import sys
import time
import unittest
from unittest import mock

from comun import su
from test_provision_entorno import Silo


def libvirt_simulado(dominios):
    """Un sustituto de virsh() con estos dominios: {nombre: (estado, [discos])}."""
    def virsh(*argumentos):
        orden, resto = argumentos[0], argumentos[1:]
        if orden == "list":
            return 0, "".join(d + "\n" for d in dominios) + "\n", ""
        if resto and resto[0] not in dominios:
            return 1, "", "error: failed to get domain '%s'\n" % resto[0]
        if orden == "dominfo":
            return 0, "Name: %s\n" % resto[0], ""
        if orden == "domstate":
            return 0, dominios[resto[0]][0] + "\n\n", ""
        if orden == "domblklist":
            filas = ["vd%s       %s" % (chr(ord("a") + i), f)
                     for i, f in enumerate(dominios[resto[0]][1])]
            return 0, " Target   Source\n------------------\n" + "\n".join(filas) + "\n\n", ""
        if orden == "domifaddr":
            return 0, "", ""
        return 0, "", ""
    return mock.patch.object(su, "virsh", virsh)


class TestTextos(unittest.TestCase):

    def test_rellenar_cuenta_caracteres(self):
        self.assertEqual(su.rellenar("en ejecución", 13), "en ejecución ")
        self.assertEqual(su.rellenar("abc", 2), "abc")

    def test_descripciones(self):
        s = Silo("--listar")
        s.o.respaldos = {s.ruta("server1.qcow2"): s.ruta("noble-server-cloudimg-amd64.img"),
                         s.ruta("base.qcow2"): s.ruta("debian12.qcow2"),
                         s.ruta("b.qcow2"): s.ruta("base.qcow2"),
                         s.ruta("a.qcow2"): s.ruta("base.qcow2"),
                         s.ruta("suelto.qcow2"): ""}
        self.assertEqual(su.descripcion_discos(s.o, []), "sin discos en el silo")
        self.assertEqual(
            su.descripcion_discos(s.o, [s.ruta("server1.qcow2"), s.ruta("server1-vdb.qcow2")]),
            "server1.qcow2 (copia de noble-server-cloudimg-amd64.img) + 1 discos extra")
        self.assertEqual(su.descripcion_disco_suelto(s.o, s.ruta("base.qcow2")),
                         "copia de debian12.qcow2; imagen base de: a.qcow2, b.qcow2")
        self.assertEqual(su.descripcion_disco_suelto(s.o, s.ruta("suelto.qcow2")), "disco suelto")
        self.assertIn("Debian 12", su.descripcion_disco_suelto(s.o, s.ruta("debian12.qcow2")))


class TestIpDeLaMaquina(unittest.TestCase):
    """La IP que dan --listar y el asistente. Con IP fija, ni el DHCP ni las
    tablas ARP la conocen: si el agente aún no contesta, la de su cloud-init."""

    def setUp(self):
        self.s = Silo("--listar")
        directorio = self.s.ruta("cloudinit-alu0000-server1")
        os.makedirs(directorio)
        with open(os.path.join(directorio, "cip-net.yaml"), "w") as f:
            f.write("version: 2\nethernets:\n  enp1s0:\n    addresses:\n"
                    "      - 192.168.7.50/24\n    routes:\n      - to: default\n"
                    "        via: 192.168.7.1\n    nameservers:\n      addresses:\n"
                    "        - 150.214.186.69\n        - 150.214.130.15\n")
        # --listar solo muestra las que tienen discos en el silo
        open(self.s.ruta("server1.qcow2"), "w").close()
        self.s.o.respaldos = {}
        self.dominios = {"alu0000-server1": ("running", [self.s.ruta("server1.qcow2")]),
                         "alu0000-dhcp": ("running", [])}

    def ip(self, dominio, agente=""):
        with libvirt_simulado(self.dominios), \
                mock.patch.object(su, "obtener_ip_agente", return_value=agente):
            return su.ip_dominio(self.s.o, dominio)

    def test_sin_agente_la_ip_fija_de_su_cloud_init(self):
        self.assertEqual(self.ip("alu0000-server1"), "192.168.7.50")

    def test_la_del_agente_manda(self):
        self.assertEqual(self.ip("alu0000-server1", agente="192.168.7.61"), "192.168.7.61")

    def test_sin_ip_fija_ni_agente_ni_dhcp(self):
        self.assertEqual(self.ip("alu0000-dhcp"), "-")

    def test_la_simulacion_no_cuenta(self):
        os.rename(self.s.ruta("cloudinit-alu0000-server1"),
                  self.s.ruta("cloudinit-alu0000-dhcp.dry-run"))
        self.assertEqual(self.ip("alu0000-dhcp"), "-")

    def test_listar_la_muestra(self):
        with libvirt_simulado(self.dominios), \
                mock.patch.object(su, "obtener_ip_agente", return_value=""), \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            su.listar_maquinas(self.s.o)
        self.assertRegex(salida.getvalue(), r"alu0000-server1 +en ejecución +192\.168\.7\.50 ")


class TestEliminar(unittest.TestCase):

    def test_plan(self):
        s = Silo("--eliminar", "server1", "ajena", "nada")
        for nombre in ("server1.qcow2", "server1-vdb.qcow2", "otra.qcow2"):
            open(s.ruta(nombre), "w").close()
        os.makedirs(s.ruta("cloudinit-alu0000-server1.dry-run"))
        s.o.respaldos = {}
        dominios = {"alu0000-server1": ("running", [s.ruta("server1.qcow2")]),
                    "alu0000-ajena": ("running", ["/otra/parte/ajena.qcow2"]),
                    "alu0000-otra": ("shut off", [s.ruta("otra.qcow2")])}
        with libvirt_simulado(dominios):
            plan = su.planificar_eliminacion(s.o, ["server1", "ajena", "nada"])
        self.assertEqual(plan.dominios, ["alu0000-server1"])
        self.assertEqual(plan.ficheros, [s.ruta("server1.qcow2"), s.ruta("server1-vdb.qcow2")])
        self.assertEqual(plan.dirs, [s.ruta("cloudinit-alu0000-server1.dry-run")])
        self.assertEqual(len(plan.conservados), 1)
        self.assertIn("máquina alu0000-ajena: sus discos no están en su silo", plan.conservados[0])
        self.assertEqual(plan.sin_nada, ["nada"])

    def test_nada_que_eliminar_error_22(self):
        s = Silo("--si", "--eliminar", "server9")
        s.o.respaldos = {}
        with libvirt_simulado({}), self.assertRaises(su.ErrorProvision) as c:
            su.eliminar_maquinas(s.o, ["server9"])
        self.assertEqual(c.exception.codigo, 22)
        self.assertIn("'server9': no existe la máquina alu0000-server9", c.exception.mensaje)
        self.assertIn("provision --listar", c.exception.mensaje)

    def test_eliminar_todo_respeta_el_prefijo_y_las_imagenes_cloud(self):
        s = Silo("--si", "--prefijo", "demo", "--eliminar-todo")
        for nombre in ("demo-suelto.qcow2", "otro.qcow2", "debian12.qcow2"):
            open(s.ruta(nombre), "w").close()
        s.o.respaldos = {}
        with libvirt_simulado({}), contextlib.redirect_stdout(io.StringIO()) as salida:
            su.eliminar_todo(s.o)
        self.assertEqual(sorted(os.listdir(s.o.silo)), ["debian12.qcow2", "otro.qcow2"])
        self.assertIn("disco %s eliminado" % s.ruta("demo-suelto.qcow2"), salida.getvalue())



def libvirt_que_falla(dominios, falla, listas=None, ordenes=None):
    """Como libvirt_simulado, pero las órdenes de falla (tuplas de argumentos,
    o solo el nombre de la orden) fallan. listas: las sucesivas respuestas de
    «list» (la última se repite; None, que falla); por defecto, siempre los
    mismos dominios. ordenes: una lista donde anotar cada orden."""
    listas = list(listas) if listas else [list(dominios)]
    base = libvirt_simulado(dominios).new

    def virsh(*argumentos):
        if ordenes is not None:
            ordenes.append(argumentos)
        if argumentos in falla or argumentos[0] in falla:
            return 1, "", "error: failed to connect to the hypervisor\n"
        if argumentos[0] == "list":
            actuales = listas.pop(0) if len(listas) > 1 else listas[0]
            if actuales is None:
                return 1, "", "error: failed to connect to the hypervisor\n"
            return 0, "".join(d + "\n" for d in actuales) + "\n", ""
        return base(*argumentos)
    return mock.patch.object(su, "virsh", virsh)


class TestSiUnaMaquinaNoSePuedeEliminar(unittest.TestCase):
    """Si libvirt no deja eliminar una máquina, se eliminan las demás, se
    conserva lo de esa (con las imágenes base de sus discos) y el error 22 dice
    qué ha pasado y cómo terminar."""

    def test_eliminar_todo_sigue_con_lo_demas(self):
        s = Silo("--si", "--prefijo", "demo", "--eliminar-todo")
        # demo-server1-vdb.qcow2 lleva el nombre de server1 aunque no lo tenga
        # conectado; demo-base.qcow2, sin máquina, es la imagen base de su disco,
        # y demo-raiz.qcow2, la de demo-base.qcow2
        for nombre in ("demo-server1.qcow2", "demo-server1-vdb.qcow2", "demo-server2.qcow2",
                       "demo-suelto.qcow2", "demo-base.qcow2", "demo-raiz.qcow2"):
            open(s.ruta(nombre), "w").close()
        for nombre in ("cloudinit-demo-server1", "cloudinit-demo-server2"):
            os.makedirs(s.ruta(nombre))
        s.o.respaldos = {s.ruta("demo-server1.qcow2"): s.ruta("demo-base.qcow2"),
                         s.ruta("demo-base.qcow2"): s.ruta("demo-raiz.qcow2")}
        dominios = {"demo-server1": ("shut off", [s.ruta("demo-server1.qcow2")]),
                    "demo-server2": ("shut off", [s.ruta("demo-server2.qcow2")])}
        falla = {("undefine", "demo-server1") + su.OPCIONES_UNDEFINE}
        with libvirt_que_falla(dominios, falla), \
                contextlib.redirect_stdout(io.StringIO()) as salida, \
                self.assertRaises(su.ErrorProvision) as c:
            su.eliminar_todo(s.o)
        self.assertEqual(c.exception.codigo, 22)
        self.assertEqual(sorted(os.listdir(s.o.silo)),
                         ["cloudinit-demo-server1", "demo-base.qcow2", "demo-raiz.qcow2",
                          "demo-server1-vdb.qcow2", "demo-server1.qcow2"])
        self.assertIn("✘ máquina demo-server1: no se ha podido eliminar", salida.getvalue())
        self.assertIn("✔ máquina demo-server2 eliminada", salida.getvalue())
        m = c.exception.mensaje
        self.assertTrue(m.startswith("No se ha podido eliminar la máquina:\n"
                                     "  demo-server1: failed to connect to the hypervisor\n"
                                     "Ha quedado apagada, y se conserva lo suyo:\n"), m)
        self.assertIn("\n  disco    %s\n" % s.ruta("demo-server1.qcow2"), m)
        self.assertIn("\n  ficheros %s/\n" % s.ruta("cloudinit-demo-server1"), m)
        self.assertIn("\n  disco    %s (imagen base de un disco que se conserva)\n"
                      % s.ruta("demo-base.qcow2"), m)
        self.assertNotIn("ficha", m)
        self.assertIn("\n  %s --prefijo demo --eliminar-todo\n" % su.orden_provision(), m)
        self.assertTrue(m.endswith("\n  " + su.orden_undefine("demo-server1")), m)
        self.assertNotIn("rm ", m)

    def test_eliminar_conserva_la_imagen_base_de_las_que_fallan(self):
        s = Silo("--si", "--eliminar", "server1", "server2", "server3", "gluster-base")
        for nombre in ("server1.qcow2", "server2.qcow2", "server3.qcow2", "gluster-base.qcow2",
                       "datos.qcow2"):
            open(s.ruta(nombre), "w").close()
        base = s.ruta("gluster-base.qcow2")
        s.o.respaldos = {s.ruta("server%d.qcow2" % i): base for i in (1, 2, 3)}
        # datos.qcow2 está conectado a server1 sin llevar su nombre
        dominios = {"alu0000-server1": ("running", [s.ruta("server1.qcow2"),
                                                    s.ruta("datos.qcow2")]),
                    "alu0000-server2": ("shut off", [s.ruta("server2.qcow2")]),
                    "alu0000-server3": ("shut off", [s.ruta("server3.qcow2")])}
        simulado = libvirt_simulado(dominios).new

        def virsh(*argumentos):
            if argumentos[0] == "undefine" and argumentos[1] != "alu0000-server3":
                return 1, "", ("error: Failed to undefine domain '%s'\nerror: Requested operation "
                               "is not valid: no se puede (simulado)\n" % argumentos[1])
            return simulado(*argumentos)
        with mock.patch.object(su, "virsh", virsh), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(su.ErrorProvision) as c:
            su.eliminar_maquinas(s.o, ["server1", "server2", "server3", "gluster-base"])
        self.assertEqual(sorted(os.listdir(s.o.silo)),
                         ["datos.qcow2", "gluster-base.qcow2", "server1.qcow2", "server2.qcow2"])
        m = c.exception.mensaje
        self.assertTrue(m.startswith(
            "No se han podido eliminar estas máquinas:\n"
            "  alu0000-server1: Requested operation is not valid: no se puede (simulado)\n"
            "  alu0000-server2: Requested operation is not valid: no se puede (simulado)\n"
            "Han quedado apagadas, y se conserva lo suyo:\n"), m)
        self.assertIn("\n  disco    %s (imagen base de un disco que se conserva)\n" % base, m)
        # También gluster-base, que se ha conservado; server3 ya no tiene nada
        self.assertIn("\n  %s --eliminar server1 server2 gluster-base\n" % su.orden_provision(), m)
        self.assertIn("elimine las máquinas a mano", m)
        self.assertIn("\n  %s\n  %s\n" % (su.orden_undefine("alu0000-server1"),
                                            su.orden_undefine("alu0000-server2")), m)
        # El disco sin su nombre no lo encontraría --eliminar una vez eliminada la máquina
        self.assertTrue(m.endswith("\nY los discos que no llevan su nombre, que esa orden ya no "
                                   "encontrará:\n  rm %s" % s.ruta("datos.qcow2")), m)

    def test_la_equivalencia_quita_las_mismas_opciones(self):
        """tools/equivalencia.py las quita antes de comparar con ci-provision:
        tienen que ser exactamente las que se usan."""
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
            __file__))), "tools"))
        try:
            import equivalencia
        finally:
            sys.path.pop(0)
        self.assertEqual(equivalencia.OPCIONES_DE_UNDEFINE, " " + " ".join(su.OPCIONES_UNDEFINE))
        self.assertEqual(su.orden_undefine("x"),
                         "virsh undefine x" + equivalencia.OPCIONES_DE_UNDEFINE)


class TestSiLibvirtOQemuImgFallan(unittest.TestCase):
    """Si no se puede saber qué máquinas usan los discos (o de qué disco es
    copia uno que se conserva), no se elimina nada."""

    def silo_con_discos(self, *argv):
        s = Silo("--si", *argv)
        for nombre in ("server1.qcow2", "suelto.qcow2", "de-otra.qcow2"):
            open(s.ruta(nombre), "w").close()
        s.o.respaldos = None
        return s

    def respaldos(self, s, ilegibles=()):
        def leer(ruta):
            return None if os.path.basename(ruta) in ilegibles else ""
        return mock.patch.object(su, "leer_respaldo", leer)

    def test_sin_la_lista_de_maquinas_error_38(self):
        s = self.silo_con_discos("--eliminar-todo")
        dominios = {"alu0000-server1": ("shut off", [s.ruta("server1.qcow2")]),
                    "alu0001-otra": ("running", [s.ruta("de-otra.qcow2")])}
        with libvirt_que_falla(dominios, {"list"}), self.respaldos(s), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(su.ErrorProvision) as c:
            su.eliminar_todo(s.o)
        self.assertEqual(c.exception.codigo, 38)
        self.assertIn("virsh list --all", c.exception.mensaje)
        self.assertEqual(len(os.listdir(s.o.silo)), 3)

    def test_sin_los_discos_de_una_maquina_que_sigue_ahi_error_38(self):
        s = self.silo_con_discos("--eliminar-todo")
        dominios = {"alu0000-server1": ("shut off", [s.ruta("server1.qcow2")]),
                    "alu0001-otra": ("running", [s.ruta("de-otra.qcow2")])}
        falla = {("domblklist", "alu0001-otra", "--inactive")}
        with libvirt_que_falla(dominios, falla), self.respaldos(s), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(su.ErrorProvision) as c:
            su.eliminar_todo(s.o)
        self.assertEqual(c.exception.codigo, 38)
        self.assertIn("alu0001-otra", c.exception.mensaje)
        self.assertEqual(len(os.listdir(s.o.silo)), 3)

    def test_una_maquina_que_desaparece_entre_medias_no_es_un_fallo(self):
        # Otro alumno la elimina entre el list y su domblklist
        s = self.silo_con_discos("--eliminar-todo")
        os.remove(s.ruta("de-otra.qcow2"))
        dominios = {"alu0000-server1": ("shut off", [s.ruta("server1.qcow2")]),
                    "alu0001-otra": ("running", [])}
        falla = {("domblklist", "alu0001-otra", "--inactive")}
        listas = [["alu0000-server1", "alu0001-otra"], ["alu0000-server1", "alu0001-otra"],
                  ["alu0000-server1"]]
        with libvirt_que_falla(dominios, falla, listas), self.respaldos(s), \
                contextlib.redirect_stdout(io.StringIO()):
            su.eliminar_todo(s.o)
        self.assertEqual(os.listdir(s.o.silo), [])

    def test_eliminar_una_si_falla_la_lista_error_38(self):
        s = self.silo_con_discos("--eliminar", "server1")
        dominios = {"alu0000-server1": ("shut off", [s.ruta("server1.qcow2")]),
                    "alu0001-otra": ("running", [s.ruta("server1.qcow2")])}
        with libvirt_que_falla(dominios, {"list", "dominfo"}), self.respaldos(s), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(su.ErrorProvision) as c:
            su.eliminar_maquinas(s.o, ["server1"])
        self.assertEqual(c.exception.codigo, 38)
        self.assertTrue(os.path.exists(s.ruta("server1.qcow2")))

    def test_sin_la_imagen_base_de_un_disco_que_se_conserva_error_22(self):
        # de-otra.qcow2 lo usa otra máquina y no se puede leer de qué es copia:
        # podría serlo de cualquiera de los otros, así que no se borra nada
        s = self.silo_con_discos("--eliminar-todo")
        dominios = {"alu0001-otra": ("running", [s.ruta("de-otra.qcow2")])}
        with libvirt_simulado(dominios), self.respaldos(s, ilegibles={"de-otra.qcow2"}), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(su.ErrorProvision) as c:
            su.eliminar_todo(s.o)
        self.assertEqual(c.exception.codigo, 22)
        self.assertEqual(len(os.listdir(s.o.silo)), 3)
        self.assertIn("ls -l %s" % s.ruta("de-otra.qcow2"), c.exception.mensaje)

    def test_eliminar_con_una_imagen_base_ilegible_no_toca_la_maquina(self):
        s = self.silo_con_discos("--eliminar", "server1")
        open(s.ruta("otro-roto.qcow2"), "w").close()
        dominios = {"alu0000-server1": ("shut off", [s.ruta("server1.qcow2")])}
        ordenes = []
        with libvirt_que_falla(dominios, set(), ordenes=ordenes), \
                self.respaldos(s, ilegibles={"de-otra.qcow2", "otro-roto.qcow2"}), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(su.ErrorProvision) as c:
            su.eliminar_maquinas(s.o, ["server1"])
        self.assertEqual(c.exception.codigo, 22)
        self.assertNotIn("undefine", [orden[0] for orden in ordenes])
        self.assertTrue(os.path.exists(s.ruta("server1.qcow2")))
        self.assertIn("de-otra.qcow2", c.exception.mensaje)
        self.assertIn("otro-roto.qcow2", c.exception.mensaje)

    def test_un_disco_suelto_ilegible_se_puede_eliminar(self):
        # De lo que se elimina no hace falta saber de qué es copia (sin
        # máquinas: con ellas, sus discos se deciden antes, con los sueltos
        # como si se conservaran)
        s = self.silo_con_discos("--eliminar-todo")
        os.remove(s.ruta("de-otra.qcow2"))
        with libvirt_simulado({}), self.respaldos(s, ilegibles={"suelto.qcow2"}), \
                contextlib.redirect_stdout(io.StringIO()):
            su.eliminar_todo(s.o)
        self.assertEqual(os.listdir(s.o.silo), [])

    def test_crear_con_un_disco_que_existe_y_una_imagen_base_ilegible_error_21(self):
        s = self.silo_con_discos("server1")
        s.o.obj_dominios, s.o.obj_ficheros = ["alu0000-server1"], [s.ruta("server1.qcow2")]
        with libvirt_simulado({}), self.respaldos(s, ilegibles={"de-otra.qcow2"}), \
                self.assertRaises(su.ErrorProvision) as c:
            su.comprobar_conflictos(s.o)
        self.assertEqual(c.exception.codigo, 21)
        self.assertIn("ls -l %s" % s.ruta("de-otra.qcow2"), c.exception.mensaje)

    def test_si_la_lista_falla_al_repetirla_error_38(self):
        # Falla el domblklist y, al comprobar si la máquina sigue, también el list
        dominios = {"alu0001-otra": ("running", ["/x/de-otra.qcow2"])}
        falla = {("domblklist", "alu0001-otra", "--inactive")}
        with libvirt_que_falla(dominios, falla, [None]), \
                self.assertRaises(su.ErrorProvision) as c:
            su.discos_persistentes("alu0001-otra")
        self.assertEqual(c.exception.codigo, 38)

    def test_sin_los_discos_de_una_maquina_propia_error_38(self):
        # No se toma por una máquina de otro: no se sabe de quién es
        s = self.silo_con_discos("--limpiar", "server1")
        s.o.obj_dominios, s.o.obj_ficheros = ["alu0000-server1"], [s.ruta("server1.qcow2")]
        dominios = {"alu0000-server1": ("shut off", [s.ruta("server1.qcow2")])}
        falla = {("domblklist", "alu0000-server1", "--inactive")}
        with libvirt_que_falla(dominios, falla), self.respaldos(s), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(su.ErrorProvision) as c:
            su.comprobar_conflictos(s.o)
        self.assertEqual(c.exception.codigo, 38)
        self.assertIn("alu0000-server1", c.exception.mensaje)

    def limpiar_server1(self, discos, dominios=None, ilegibles=(), *, existen=(),
                        opciones=("--si",), falla=(), base=None):
        """Lo que dice --limpiar server1 si server1 tiene esos discos."""
        s = self.silo_con_discos("--limpiar", *opciones, "server1")
        if base:
            s.o.base_img = s.ruta(base)
        for nombre in existen:
            open(s.ruta(nombre), "w").close()
        s.o.obj_dominios, s.o.obj_ficheros = ["alu0000-server1"], [s.ruta("server1.qcow2")]
        todos = {"alu0000-server1": ("shut off", [s.ruta(d) for d in discos])}
        todos.update({d: ("shut off", [s.ruta(f) for f in fs])
                      for d, fs in (dominios or {}).items()})
        with libvirt_que_falla(todos, set(falla)), \
                self.respaldos(s, ilegibles=set(ilegibles)), \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            su.comprobar_conflictos(s.o)
        return s, salida.getvalue()

    def test_limpiar_dice_que_discos_quedan_sueltos(self):
        extras = ["server1-vdb.qcow2", "server1-vdc.qcow2"]
        s, salida = self.limpiar_server1(["server1.qcow2"] + extras, existen=extras)
        self.assertIn("no se eliminan y quedarán sueltos en su silo:\n"
                      "  server1-vdb.qcow2\n  server1-vdc.qcow2\n", salida)
        self.assertIn("\n  rm %s %s\n" % (s.ruta(extras[0]), s.ruta(extras[1])), salida)
        self.assertNotIn("  disco    %s" % s.ruta(extras[0]), salida)
        # La orden, cuando la máquina que los usa ya no existe
        self.assertLess(salida.index("dominio alu0000-server1 eliminado"), salida.index("  rm "))

    def test_limpiar_no_da_la_orden_de_borrarlos_si_la_maquina_sigue(self):
        extras = ["server1-vdb.qcow2"]
        _, salida = self.limpiar_server1(["server1.qcow2"] + extras, existen=extras,
                                         opciones=("--dry-run",))
        self.assertIn("quedarán sueltos", salida)
        self.assertNotIn("  rm ", salida)

    def test_limpiar_con_la_base_por_construir_da_la_orden_al_eliminar_las_maquinas(self):
        # Hasta que la base está lista las máquinas se conservan
        extras = ["server1-vdb.qcow2"]
        with mock.patch.object(su, "base_que_se_construye",
                               return_value=("alu0000-gluster-base", "/s/gluster-base.qcow2")):
            s, salida = self.limpiar_server1(["server1.qcow2"] + extras, existen=extras)
        self.assertIn("quedarán sueltos", salida)
        self.assertNotIn("  rm ", salida)
        dominios, ficheros = s.o.eliminar_con_la_base
        with libvirt_que_falla({d: ("shut off", []) for d in dominios}, set()), \
                contextlib.redirect_stdout(io.StringIO()) as despues:
            su.eliminar_elementos(s.o, list(dominios), list(ficheros))
        self.assertIn("\n  rm %s\n" % s.ruta(extras[0]), despues.getvalue())

    def test_sin_restos_de_una_base_no_recorre_las_maquinas_del_servidor(self):
        s = self.silo_con_discos("--limpiar", "--si", "server1")
        base = ("alu0000-gluster-base", s.ruta("gluster-base.qcow2"))
        with mock.patch.object(su, "cargar_dominios_vecinos") as recorrer:
            self.assertEqual(su.lo_que_estorba(s.o, base, ["alu0000-server1"],
                                               [s.ruta("server1.qcow2"), base[1]]), ([], []))
        recorrer.assert_not_called()

    def test_limpiar_dice_sin_la_orden_el_que_es_imagen_base_de_otra_copia(self):
        extras = ["server1-vdb.qcow2", "server1-vdc.qcow2"]
        s = self.silo_con_discos("--limpiar", "--si", "server1")
        for nombre in extras + ["copia.qcow2"]:
            open(s.ruta(nombre), "w").close()
        s.o.obj_dominios, s.o.obj_ficheros = ["alu0000-server1"], [s.ruta("server1.qcow2")]
        s.o.respaldos = {s.ruta("copia.qcow2"): s.ruta(extras[0])}
        dominios = {"alu0000-server1": ("shut off", [s.ruta(d) for d in
                                                     ["server1.qcow2"] + extras])}
        with libvirt_simulado(dominios), contextlib.redirect_stdout(io.StringIO()) as salida:
            su.comprobar_conflictos(s.o)
        self.assertIn("\n  %s\n" % extras[0], salida.getvalue())
        self.assertIn("\n  rm %s\n" % s.ruta(extras[1]), salida.getvalue())

    def test_limpiar_no_cuenta_una_iso_conectada(self):
        _, salida = self.limpiar_server1(["server1.qcow2", "ubuntu.iso"], existen=["ubuntu.iso"])
        self.assertNotIn("ubuntu.iso", salida)

    def test_limpiar_no_propone_borrar_la_imagen_de_partida(self):
        # server1 se hizo directamente sobre la imagen que se da ahora con --base
        _, salida = self.limpiar_server1(["mi-base.qcow2"], existen=["mi-base.qcow2"],
                                         base="mi-base.qcow2")
        self.assertIn("dominio alu0000-server1 eliminado", salida)
        self.assertNotIn("mi-base.qcow2", salida)

    def test_limpiar_sin_poder_mirar_las_demas_maquinas_sigue_sin_decirlos(self):
        # El aviso no puede parar la orden: aquí no hay ningún disco que eliminar
        s = self.silo_con_discos("--limpiar", "--si", "server1")
        os.remove(s.ruta("server1.qcow2"))
        open(s.ruta("web.qcow2"), "w").close()
        s.o.obj_dominios, s.o.obj_ficheros = ["alu0000-server1"], [s.ruta("server1.qcow2")]
        dominios = {"alu0000-server1": ("shut off", [s.ruta("web.qcow2")]),
                    "alu0001-otra": ("running", [])}
        with libvirt_que_falla(dominios, {("domblklist", "alu0001-otra", "--inactive")}), \
                self.respaldos(s), contextlib.redirect_stdout(io.StringIO()) as salida:
            su.comprobar_conflictos(s.o)
        self.assertIn("dominio alu0000-server1 eliminado", salida.getvalue())
        self.assertNotIn("  rm ", salida.getvalue())

    def test_limpiar_sin_discos_de_mas_no_dice_nada(self):
        _, salida = self.limpiar_server1(["server1.qcow2"])
        self.assertNotIn("sueltos", salida)
        # Conectado, pero ya borrado a mano: no queda nada suelto
        _, salida = self.limpiar_server1(["server1.qcow2", "server1-vdb.qcow2"])
        self.assertNotIn("sueltos", salida)

    def test_limpiar_no_propone_borrar_el_disco_que_usa_otra_maquina(self):
        extras = ["server1-vdb.qcow2", "server1-vdc.qcow2"]
        s, salida = self.limpiar_server1(["server1.qcow2"] + extras, {"alu0000-web": extras[1:]},
                                         existen=extras)
        self.assertIn("\n  rm %s\n" % s.ruta(extras[0]), salida)
        self.assertNotIn(extras[1], salida)      # no queda suelto: lo usa la otra

    def test_limpiar_sin_poder_comprobar_los_sueltos_los_dice_sin_la_orden(self):
        # Una imagen base ilegible no impide ahora lo que antes no impedía: sin
        # server1.qcow2 en el silo no hay ningún disco que eliminar
        s = self.silo_con_discos("--limpiar", "--si", "server1")
        os.remove(s.ruta("server1.qcow2"))
        open(s.ruta("server1-vdb.qcow2"), "w").close()
        s.o.obj_dominios, s.o.obj_ficheros = ["alu0000-server1"], [s.ruta("server1.qcow2")]
        dominios = {"alu0000-server1": ("shut off", [s.ruta("server1-vdb.qcow2")])}
        with libvirt_simulado(dominios), self.respaldos(s, ilegibles={"de-otra.qcow2"}), \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            su.comprobar_conflictos(s.o)
        self.assertIn("  server1-vdb.qcow2\n", salida.getvalue())
        self.assertNotIn("  rm ", salida.getvalue())

    def test_leer_respaldo_distingue_sin_imagen_base_de_ilegible(self):
        respuestas = {"/s/copia.qcow2": (0, '{"backing-filename": "base.qcow2"}', ""),
                      "/s/suelto.qcow2": (0, '{"format": "qcow2"}', ""),
                      "/s/cerrado.qcow2": (1, "", "Permission denied\n")}
        with mock.patch.object(su, "ejecutar", lambda orden, **_: respuestas[orden[-1]]):
            self.assertEqual(su.leer_respaldo("/s/copia.qcow2"), "/s/base.qcow2")
            self.assertEqual(su.leer_respaldo("/s/suelto.qcow2"), "")
            self.assertIsNone(su.leer_respaldo("/s/cerrado.qcow2"))

    def test_listar_no_cambia_si_no_se_puede_leer_una_imagen_base(self):
        s = self.silo_con_discos("--listar")
        with libvirt_simulado({}), self.respaldos(s, ilegibles={"suelto.qcow2"}):
            self.assertEqual(su.descripcion_disco_suelto(s.o, s.ruta("suelto.qcow2")),
                             "disco suelto")

class TestLimiteDeTiempo(unittest.TestCase):
    """Las consultas a libvirt y a qemu-img tienen límite de tiempo."""

    def limites(self, *ordenes):
        vistos = []

        def ejecutar(argv, timeout=None, **_):
            vistos.append(timeout)
            return 0, "{}", ""
        with mock.patch.object(su, "ejecutar", ejecutar):
            for orden in ordenes:
                orden()
        return vistos

    def test_ejecutar_distingue_el_tiempo_agotado(self):
        inicio = time.monotonic()
        with self.assertRaises(su.TiempoAgotado) as c:
            su.ejecutar(["sleep", "5"], timeout=0.3)
        self.assertLess(time.monotonic() - inicio, 3)
        self.assertEqual((c.exception.argv, c.exception.limite), (["sleep", "5"], 0.3))
        self.assertIsNone(su.ejecutar(["orden-que-no-existe"])[0])
        self.assertIsNone(su.ejecutar(["orden-que-no-existe"], timeout=5)[0])

    def test_virsh_y_qemu_img_llevan_limite(self):
        with mock.patch.dict(os.environ, {"CI_PROVISION_VIRSH_TIMEOUT": ""}):
            self.assertEqual(self.limites(lambda: su.virsh("list", "--all"),
                                          lambda: su.virsh("snapshot-create-as", "x", "y"),
                                          lambda: su.qemu_info("/no/existe")),
                             [60, 300, 60])
        with mock.patch.dict(os.environ, {"CI_PROVISION_VIRSH_TIMEOUT": "2"}):
            self.assertEqual(self.limites(lambda: su.virsh("list", "--all"),
                                          lambda: su.virsh("snapshot-create-as", "x", "y")),
                             [2, 2])

    def test_virsh_que_no_contesta_error_38(self):
        def no_contesta(argv, timeout=None, **_):
            raise su.TiempoAgotado(argv, timeout)
        with mock.patch.object(su, "ejecutar", no_contesta), \
                mock.patch.dict(os.environ, {"CI_PROVISION_VIRSH_TIMEOUT": ""}):
            with self.assertRaises(su.ErrorProvision) as c:
                su.virsh("list", "--all", "--name")
            self.assertEqual(c.exception.codigo, 38)
            self.assertIn("no ha contestado en 60 s a «virsh list»", c.exception.mensaje)
            with self.assertRaises(su.ErrorProvision) as c:
                su.qemu_info("/silo/disco.qcow2")
            self.assertEqual(c.exception.codigo, 38)
            self.assertIn("«qemu-img info» no ha contestado en 60 s", c.exception.mensaje)
            self.assertIn("/silo/disco.qcow2", c.exception.mensaje)

    def test_todas_las_consultas_a_qemu_img_llevan_limite(self):
        # Con --base: también la que mira si otra máquina tiene la imagen abierta
        s = Silo("--base", "mibase.qcow2", "server1")
        open(s.ruta("mibase.qcow2"), "w").close()
        limites = []

        def ejecutar(argv, timeout=None, **_):
            if argv[0] == "qemu-img":
                limites.append(timeout)
            if argv[:2] == ["qemu-img", "info"] and "-U" not in argv and "--output=json" in argv:
                return 1, "", "Failed to get shared \"write\" lock"
            if argv[:2] == ["qemu-img", "info"] and "--output=json" not in argv:
                return 1, "", "Failed to get shared \"write\" lock"
            return 0, '{"format": "qcow2"}', ""
        with mock.patch.object(su, "ejecutar", ejecutar), libvirt_simulado({}):
            with self.assertRaises(su.ErrorProvision) as c:
                su.comprobar_imagen_base(s.o)
        self.assertEqual(c.exception.codigo, 39)
        self.assertGreaterEqual(len(limites), 3)
        self.assertNotIn(None, limites)

    def test_las_demas_ordenes_con_limite_siguen_igual(self):
        def no_contesta(argv, timeout=None, **_):
            raise su.TiempoAgotado(argv, timeout)
        with mock.patch.object(su, "ejecutar", no_contesta):
            self.assertEqual(su.rutas_del_servidor(), [])
            s = Silo("server1")
            with self.assertRaises(su.ErrorProvision) as c:
                su.crear_clave(s.o)
            self.assertEqual(c.exception.codigo, 31)


if __name__ == "__main__":
    unittest.main()
