"""provision, fase 3: confirmaciones y deshacer lo creado (sin libvirt)."""

import contextlib
import errno
import io
import os
import signal
import stat
import sys
import time
import unittest
from unittest import mock

from comun import su
from test_provision_entorno import Silo


class TestConfirmar(unittest.TestCase):

    def test_con_si_no_pregunta(self):
        s = Silo("--si", "server1")
        with contextlib.redirect_stdout(io.StringIO()) as salida:
            self.assertTrue(su.confirmar(s.o, "¿Eliminar?"))
        self.assertEqual(salida.getvalue(), "¿Eliminar? [s/N] s   (--si)\n")

    def test_sin_terminal_error_23(self):
        s = Silo("server1")
        with mock.patch.object(sys, "stdin", io.StringIO("s\n")):
            with self.assertRaises(su.ErrorProvision) as c:
                su.confirmar(s.o, "¿Eliminar?")
        self.assertEqual(c.exception.codigo, 23)
        self.assertIn("--si", c.exception.mensaje)

    def test_respuestas(self):
        s = Silo("server1")
        for texto, esperado in (("s\n", True), ("  Sí \n", True), ("SÍ\n", True), ("si\n", True),
                                ("n\n", False), ("\n", False), ("yes\n", False), ("s", False),
                                ("", False)):
            entrada = io.StringIO(texto)
            entrada.isatty = lambda: True
            with mock.patch.object(sys, "stdin", entrada), \
                    contextlib.redirect_stderr(io.StringIO()), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(su.confirmar(s.o, "¿Eliminar?"), esperado, repr(texto))


class TestDeshacer(unittest.TestCase):

    def test_solo_lo_de_esta_ejecucion(self):
        s = Silo("server1")
        for nombre in ("server1.qcow2", "otro.qcow2"):
            open(s.ruta(nombre), "w").close()
        su.generar_cloudinit(s.o, "alu0000-server1", "server1", "", "normal")
        s.o.discos_creados = [s.ruta("server1.qcow2"), s.ruta("server1-vdb.qcow2")]
        with contextlib.redirect_stderr(io.StringIO()) as errores:
            su.al_salir(s.o, 1, inesperado=True)
        self.assertEqual(sorted(os.listdir(s.o.silo)), ["otro.qcow2"])
        texto = errores.getvalue()
        self.assertIn("terminado de forma inesperada (código 1)", texto)
        self.assertIn("disco '%s' eliminado" % s.ruta("server1.qcow2"), texto)
        self.assertNotIn("server1-vdb", texto)     # no llegó a crearse
        self.assertIn("ficheros cloud-init", texto)

    def test_nada_que_deshacer(self):
        s = Silo("server1")
        with contextlib.redirect_stderr(io.StringIO()) as errores:
            su.al_salir(s.o, 21)
        self.assertEqual(errores.getvalue(), "")

    def test_creacion_completa_no_se_deshace(self):
        s = Silo("server1")
        open(s.ruta("server1.qcow2"), "w").close()
        s.o.discos_creados = [s.ruta("server1.qcow2")]
        s.o.dominios_creados = ["alu0000-server1"]
        s.o.creacion_completa = True
        with contextlib.redirect_stderr(io.StringIO()) as errores:
            su.al_salir(s.o, 130, interrumpido=True)
        self.assertTrue(os.path.exists(s.ruta("server1.qcow2")))
        self.assertIn("Interrumpido por el usuario.", errores.getvalue())
        self.assertIn("OJO: no se ha expulsado el medio", errores.getvalue())


class TerminalCerrada(io.StringIO):
    """Una salida de errores en la que no se puede escribir (sesión SSH caída)."""

    def write(self, texto):
        raise OSError(errno.EIO, "Input/output error")


class TestMarchaAtrasSinInterrupciones(unittest.TestCase):
    """La marcha atrás termina aunque llegue otra señal, no se pueda escribir
    en la terminal o libvirt deje de contestar."""

    def setUp(self):
        anteriores = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
        self.addCleanup(lambda: [signal.signal(s, h) for s, h in anteriores.items()])
        self.s = Silo("server1")
        for nombre in ("server1.qcow2", "server1-vdb.qcow2"):
            open(self.s.ruta(nombre), "w").close()
        su.generar_cloudinit(self.s.o, "alu0000-server1", "server1", "", "normal")
        self.s.o.discos_creados = [self.s.ruta("server1.qcow2"), self.s.ruta("server1-vdb.qcow2")]
        self.s.o.dominios_creados = ["alu0000-server1"]
        self.ordenes = []

    def libvirt(self, al_llamar=None):
        # domblklist da los discos de esta ejecución, como haría libvirt con el
        # dominio que ha definido
        discos = "".join(" vd%s   %s\n" % (letra, ruta) for letra, ruta
                         in zip("ab", self.s.o.discos_creados))

        def ejecutar(argv, **_):
            self.ordenes.append(" ".join(argv))
            if al_llamar:
                al_llamar(argv)
            if argv[1] == "domblklist":
                return 0, " Target   Source\n---\n" + discos, ""
            return 0, "", ""
        return mock.patch.object(su, "ejecutar", ejecutar)

    def comprobar_deshecho(self):
        self.assertEqual(os.listdir(self.s.o.silo), [])
        self.assertIn("virsh undefine alu0000-server1 --snapshots-metadata --managed-save "
                      "--checkpoints-metadata --nvram", self.ordenes)

    def test_un_segundo_ctrl_c_no_la_corta(self):
        for senal in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(senal, su.senal_recibida)

        def ctrl_c(argv):
            if argv[1] == "destroy":
                os.kill(os.getpid(), signal.SIGINT)
        with self.libvirt(ctrl_c), contextlib.redirect_stderr(io.StringIO()):
            su.al_salir(self.s.o, 130, interrumpido=True)
        self.comprobar_deshecho()

    def test_sin_terminal_se_deshace_igual(self):
        with self.libvirt(), mock.patch.object(sys, "stderr", TerminalCerrada()):
            su.al_salir(self.s.o, 130, interrumpido=True)
        self.comprobar_deshecho()

    def test_sin_terminal_el_error_no_impide_deshacer(self):
        def falla(o, argv):
            o.discos_creados.extend(self.s.o.discos_creados)
            su.fallar(21, "algo ya existe")
        with self.libvirt(), mock.patch.object(su, "ejecutar_provision", falla), \
                mock.patch.object(su, "Opciones", lambda: self.s.o), \
                mock.patch.object(sys, "stderr", TerminalCerrada()):
            self.assertEqual(su.provision(["server1"]), 21)
        self.comprobar_deshecho()

    def test_un_ctrl_c_al_escribir_el_error_no_corta_nada(self):
        def falla(o, argv):
            o.discos_creados.extend(self.s.o.discos_creados)
            su.fallar(21, "algo ya existe")
        avisar = su.avisar

        def ctrl_c_al_avisar(texto=""):
            if texto.startswith("ERROR ["):
                os.kill(os.getpid(), signal.SIGINT)
            avisar(texto)
        with self.libvirt(), mock.patch.object(su, "ejecutar_provision", falla), \
                mock.patch.object(su, "Opciones", lambda: self.s.o), \
                mock.patch.object(su, "avisar", ctrl_c_al_avisar), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(su.provision(["server1"]), 21)
        self.comprobar_deshecho()

    def test_si_libvirt_contesta_no_dice_que_no(self):
        with self.libvirt(), contextlib.redirect_stderr(io.StringIO()) as errores:
            su.al_salir(self.s.o, 130, interrumpido=True)
        self.comprobar_deshecho()
        self.assertIn("dominio 'alu0000-server1' eliminado", errores.getvalue())
        self.assertNotIn("libvirt no contesta", errores.getvalue())

    def test_sin_salida_de_errores_termina_con_su_codigo(self):
        # Lanzado con 2>&-: Python deja sys.stderr en None
        def falla(o, argv):
            o.discos_creados.extend(self.s.o.discos_creados)
            su.fallar(21, "algo ya existe")
        with self.libvirt(), mock.patch.object(su, "ejecutar_provision", falla), \
                mock.patch.object(su, "Opciones", lambda: self.s.o), \
                mock.patch.object(sys, "stderr", None), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(su.provision(["server1"]), 21)
        self.comprobar_deshecho()

    def test_si_libvirt_no_contesta_con_la_maquina_creada_avisa_del_medio(self):
        self.s.o.creacion_completa = True
        with contextlib.redirect_stderr(io.StringIO()) as errores:
            su.al_salir(self.s.o, 38)
        self.assertIn("OJO: no se ha expulsado el medio", errores.getvalue())
        # Si ya se expulsó de todas, no hay nada de qué avisar
        self.s.o.expulsados.add("alu0000-server1")
        with contextlib.redirect_stderr(io.StringIO()) as errores:
            su.al_salir(self.s.o, 38)
        self.assertNotIn("OJO", errores.getvalue())

    def test_interrumpida_con_el_medio_ya_expulsado_no_avisa_del_medio(self):
        self.s.o.creacion_completa = True
        self.s.o.expulsados.add("alu0000-server1")
        for como in ({"interrumpido": True}, {"salida_cerrada": True}):
            with contextlib.redirect_stderr(io.StringIO()) as errores:
                su.al_salir(self.s.o, 130, **como)
            self.assertIn("Lo creado se conserva", errores.getvalue())
            self.assertNotIn("OJO", errores.getvalue())
        # Sin expulsar, sí
        self.s.o.expulsados.clear()
        for como in ({"interrumpido": True}, {"salida_cerrada": True}):
            with contextlib.redirect_stderr(io.StringIO()) as errores:
                su.al_salir(self.s.o, 130, **como)
            self.assertIn("OJO: no se ha expulsado el medio", errores.getvalue())

    def test_se_anota_a_que_maquinas_se_les_ha_quitado_el_medio(self):
        quitado = []

        def virsh(*argumentos):
            if argumentos[0] == "change-media":
                quitado.append(argumentos[1])
            if argumentos[0] == "domblklist" and argumentos[1] == "alu0000-server1" \
                    and argumentos[1] not in quitado:
                return 0, " Target   Source\n---\n sda   /silo/x-cloudinit.iso\n", ""
            return 0, " Target   Source\n---\n", ""
        with mock.patch.object(su, "virsh", virsh), contextlib.redirect_stdout(io.StringIO()):
            su.eject_cloudinit_media(self.s.o, "alu0000-server1")
            su.eject_cloudinit_media(self.s.o, "alu0000-server2")   # sin medio: ya está
        self.assertEqual(self.s.o.expulsados, {"alu0000-server1", "alu0000-server2"})

    def test_si_libvirt_no_contesta_se_conservan_los_discos(self):
        self.s.o.dominios_creados = ["alu0000-server1", "alu0000-server2"]
        antes = sorted(os.listdir(self.s.o.silo))

        def no_contesta(argv):
            if argv[1] == "destroy":
                raise su.TiempoAgotado(argv, 60)
        with self.libvirt(no_contesta), contextlib.redirect_stderr(io.StringIO()) as errores:
            su.al_salir(self.s.o, 130, interrumpido=True)
        # Los dominios pueden seguir definidos: sus discos y sus ficheros cloud-init se quedan
        self.assertEqual(sorted(os.listdir(self.s.o.silo)), antes)
        # Tras la primera orden sin respuesta, no se le pregunta nada más a libvirt
        self.assertEqual(self.ordenes, ["virsh dominfo alu0000-server1",
                                        "virsh domblklist alu0000-server1 --inactive",
                                        "virsh destroy alu0000-server1"])
        texto = errores.getvalue()
        for dominio in ("alu0000-server1", "alu0000-server2"):
            self.assertIn("dominio '%s': libvirt no contesta" % dominio, texto)
        self.assertIn("provision --eliminar server1 server2", texto)
        self.assertIn("(espere a que termine)", texto)

    def test_solo_se_conservan_los_ficheros_de_la_maquina_en_duda(self):
        # Dos máquinas: la primera se elimina bien y libvirt deja de contestar
        # con la segunda. Lo de la primera se borra; lo de la segunda, no
        o = self.s.o
        open(self.s.ruta("server2.qcow2"), "w").close()
        su.generar_cloudinit(o, "alu0000-server2", "server2", "", "normal")
        o.discos_creados.append(self.s.ruta("server2.qcow2"))
        o.dominios_creados = ["alu0000-server1", "alu0000-server2"]
        o.ficheros_de = {
            "alu0000-server1": [self.s.ruta("server1.qcow2"), self.s.ruta("server1-vdb.qcow2"),
                                self.s.ruta("cloudinit-alu0000-server1")],
            "alu0000-server2": [self.s.ruta("server2.qcow2"),
                                self.s.ruta("cloudinit-alu0000-server2")]}

        def no_contesta(argv):
            if argv[1:3] == ["destroy", "alu0000-server2"]:
                raise su.TiempoAgotado(argv, 60)
        with self.libvirt(no_contesta), contextlib.redirect_stderr(io.StringIO()) as errores:
            su.al_salir(o, 130, interrumpido=True)
        self.assertEqual(sorted(os.listdir(o.silo)), ["cloudinit-alu0000-server2", "server2.qcow2"])
        self.assertIn("provision --eliminar server2\n", errores.getvalue())

    def test_si_no_se_sabe_de_quien_es_cada_fichero_se_conserva_todo(self):
        o = self.s.o
        antes = sorted(os.listdir(o.silo))
        o.ficheros_de = {}

        def no_contesta(argv):
            if argv[1] == "destroy":
                raise su.TiempoAgotado(argv, 60)
        with self.libvirt(no_contesta), contextlib.redirect_stderr(io.StringIO()):
            su.al_salir(o, 130, interrumpido=True)
        self.assertEqual(sorted(os.listdir(o.silo)), antes)


class TestEjecucionesSimultaneas(unittest.TestCase):
    """Dos ejecuciones del mismo alumno a la vez no se pisan: un bloqueo por
    silo y, justo antes de crear, que no exista ya lo que se va a crear."""

    def setUp(self):
        self.s = Silo("server1")

    def otro(self):
        """Otra ejecución sobre el mismo silo."""
        o = su.Opciones({"HOME": self.s.tmp.name})
        o.silo = self.s.o.silo
        return o

    def test_el_segundo_bloqueo_da_el_error_24_con_la_hora(self):
        su.tomar_bloqueo(self.s.o)
        self.addCleanup(su.soltar_bloqueo, self.s.o)
        with self.assertRaises(su.ErrorProvision) as c:
            su.tomar_bloqueo(self.otro())
        self.assertEqual(c.exception.codigo, 24)
        self.assertIn("Ya hay otra ejecución de", c.exception.mensaje)
        self.assertIn("en marcha desde las %s" % time.strftime("%H:"), c.exception.mensaje)
        self.assertEqual(stat.S_IMODE(os.stat(self.s.ruta(".ssoo-us.lock")).st_mode), 0o600)

    def test_si_no_se_puede_abrir_el_bloqueo_lo_dice(self):
        os.mkdir(self.s.ruta(".ssoo-us.lock"))
        with self.assertRaises(su.ErrorProvision) as c:
            su.tomar_bloqueo(self.s.o)
        self.assertEqual(c.exception.codigo, 30)
        self.assertIn("No se puede usar el fichero", c.exception.mensaje)

    def test_no_sigue_enlaces_y_deja_el_fichero_en_0600(self):
        destino = os.path.join(self.s.tmp.name, "fuera")
        os.symlink(destino, self.s.ruta(".ssoo-us.lock"))
        with self.assertRaises(su.ErrorProvision) as c:
            su.tomar_bloqueo(self.s.o)
        self.assertEqual(c.exception.codigo, 30)
        self.assertFalse(os.path.exists(destino))
        os.remove(self.s.ruta(".ssoo-us.lock"))
        with open(self.s.ruta(".ssoo-us.lock"), "w"):
            pass
        os.chmod(self.s.ruta(".ssoo-us.lock"), 0o644)
        su.tomar_bloqueo(self.s.o)
        self.addCleanup(su.soltar_bloqueo, self.s.o)
        self.assertEqual(stat.S_IMODE(os.stat(self.s.ruta(".ssoo-us.lock")).st_mode), 0o600)

    def test_al_soltarlo_otra_ejecucion_lo_puede_tomar(self):
        su.tomar_bloqueo(self.s.o)
        su.soltar_bloqueo(self.s.o)
        o = self.otro()
        su.tomar_bloqueo(o)
        su.soltar_bloqueo(o)

    def test_completar_la_creacion_suelta_el_bloqueo(self):
        su.tomar_bloqueo(self.s.o)
        su.creacion_completada(self.s.o)
        self.assertTrue(self.s.o.creacion_completa)
        o = self.otro()
        su.tomar_bloqueo(o)
        su.soltar_bloqueo(o)

    def test_listar_y_dry_run_no_lo_toman(self):
        o = self.otro()
        su.tomar_bloqueo(o)
        self.addCleanup(su.soltar_bloqueo, o)
        tomados = []
        with mock.patch.object(su, "tomar_bloqueo", lambda o: tomados.append(o)), \
                mock.patch.object(su, "validar_entorno", lambda o: None), \
                mock.patch.object(su, "listar_maquinas", lambda o: None), \
                mock.patch.object(su, "ejecutar_maquina", lambda o: None), \
                mock.patch.object(su, "eliminar_maquinas", lambda o, n: None):
            su.ejecutar_provision(su.Opciones({"HOME": self.s.tmp.name}), ["--listar"])
            su.ejecutar_provision(su.Opciones({"HOME": self.s.tmp.name}), ["--dry-run", "server1"])
            su.ejecutar_provision(su.Opciones({"HOME": self.s.tmp.name}),
                                  ["--dry-run", "--eliminar", "server1"])
            self.assertEqual(tomados, [])
            su.ejecutar_provision(su.Opciones({"HOME": self.s.tmp.name}), ["server1"])
            su.ejecutar_provision(su.Opciones({"HOME": self.s.tmp.name}), ["--eliminar", "server1"])
        self.assertEqual(len(tomados), 2)

    def test_un_dominio_que_ya_existe_al_lanzar_virt_install_no_se_toca(self):
        lanzados = []
        with mock.patch.object(su, "virsh", lambda *a: (0, "", "")), \
                mock.patch.object(su, "ejecutar_recogiendo_errores", lambda argv: lanzados.append(argv) or (0, "")):
            with self.assertRaises(su.ErrorProvision) as c:
                su.crear_dominio(self.s.o, "alu0000-server1")
        self.assertEqual(c.exception.codigo, 21)
        self.assertIn("alu0000-server1", c.exception.mensaje)
        self.assertEqual((self.s.o.dominios_creados, lanzados), ([], []))

    def test_un_disco_que_ya_existe_al_crearlo_no_se_toca(self):
        for crear in (lambda r: su.crear_disco_vacio(self.s.o, r, "1G"),
                      lambda r: su.crear_disco_cow(self.s.o, r, self.s.ruta("base.qcow2"), "1G"),
                      lambda r: su.crear_disco_copia(self.s.o, r, self.s.ruta("base.qcow2"), "1G")):
            ruta = self.s.ruta("server1.qcow2")
            with open(ruta, "w") as f:
                f.write("de otra ejecución")
            lanzados = []
            with mock.patch.object(su, "ejecutar_visible",
                                   lambda argv, anotar=lanzados.append, **_: anotar(argv) or 0):
                with self.assertRaises(su.ErrorProvision) as c:
                    crear(ruta)
            self.assertEqual(c.exception.codigo, 21)
            self.assertEqual((self.s.o.discos_creados, lanzados), ([], []))
            with open(ruta) as f:
                self.assertEqual(f.read(), "de otra ejecución")

    def test_se_reconoce_la_maquina_por_su_uuid(self):
        o = self.s.o
        o.uuids["alu0000-server1"] = "uuid-de-esta"
        uuid = ["uuid-de-esta"]
        with mock.patch.object(su, "virsh", lambda *a: (0, uuid[0] + "\n", "")):
            self.assertFalse(su.sustituida(o, "alu0000-server1"))
            uuid[0] = "uuid-de-otra"
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertTrue(su.sustituida(o, "alu0000-server1"))
                self.assertFalse(su.maquina_lista(o, "alu0000-server1"))
                self.assertEqual(su.reiniciar_en_frio(o, ["alu0000-server1"]), [])
        self.assertEqual(o.paradas["alu0000-server1"], "eliminada")
        self.assertEqual(err.getvalue().count("ya no es la máquina que ha creado esta orden"), 1)

    def test_solo_da_por_reiniciadas_las_que_vuelven_a_responder(self):
        o = self.s.o
        vms = ["alu0000-server1", "alu0000-server2"]
        o.esperas.update(WAIT_TIMEOUT=0, POLL_SECS=0)
        for examen in (False, True):
            o.examen = examen
            with mock.patch.multiple(
                    su, sustituida=lambda o, vm: False, virsh=lambda *a: (0, "", ""),
                    virsh_ok=lambda *a: True, esperar_apagada=lambda o, vm: True,
                    obtener_ip_agente=lambda vm: "192.168.7.2" if vm == vms[0] else "",
                    se_ha_parado=lambda o, vm: False, on_reboot_vivo=lambda vm: "restart"), \
                    contextlib.redirect_stdout(io.StringIO()) as salida, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(su.reiniciar_en_frio(o, vms), vms[:1])
            self.assertIn("✔ alu0000-server1 reiniciada", salida.getvalue())
            self.assertNotIn("✔ alu0000-server2", salida.getvalue())
            self.assertIn("no han vuelto a responder en 0s: alu0000-server2", err.getvalue())

    def reiniciar(self, vms, ips, fallan=(), sustituidas=()):
        """reiniciar_en_frio con WAIT_TIMEOUT=0. ips: lo que contesta el agente de
        cada máquina, en cada consulta (la última respuesta se repite). Devuelve
        (las que da por buenas, las órdenes de virsh, la salida de errores)."""
        o = self.s.o
        o.esperas.update(WAIT_TIMEOUT=0, POLL_SECS=0)
        ordenes = []
        respuestas = {vm: list(r) for vm, r in ips.items()}

        def virsh(orden, vm, *resto):
            ordenes.append("%s %s" % (orden, vm))
            return (1 if "%s %s" % (orden, vm) in fallan and
                    ordenes.count("%s %s" % (orden, vm)) > (orden == "start") else 0), "", "el motivo"

        def ip(vm):
            return respuestas[vm].pop(0) if len(respuestas[vm]) > 1 else respuestas[vm][0]

        def sustituida(o, vm):      # por otra orden, después de arrancarla
            if vm in sustituidas and "start " + vm in ordenes:
                o.paradas[vm] = "eliminada"
                return True
            return False

        def se_ha_parado(o, vm):
            if "destroy " + vm in ordenes and "destroy " + vm not in fallan:
                o.paradas[vm] = "apagada"
            return vm in o.paradas
        with mock.patch.multiple(
                su, sustituida=sustituida,
                virsh=virsh, virsh_ok=lambda *a: virsh(*a)[0] == 0,
                esperar_apagada=lambda o, vm: True, obtener_ip_agente=ip,
                se_ha_parado=se_ha_parado,
                on_reboot_vivo=lambda vm: "restart"), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            return su.reiniciar_en_frio(o, vms), ordenes, err.getvalue()

    def test_vuelve_a_arrancar_la_que_no_responde(self):
        buenas, ordenes, err = self.reiniciar(["a", "b"], {"a": ["192.168.7.2"],
                                                           "b": ["", "", "192.168.7.3"]})
        self.assertEqual(buenas, ["a", "b"])
        self.assertEqual(ordenes, ["shutdown a", "shutdown b", "start a", "start b",
                                   "domstats b", "destroy b", "start b"])
        self.assertIn("AVISO: b no responde 0s después de arrancarla", err)
        self.assertNotIn("no han vuelto a responder", err)

    def test_no_fuerza_la_que_responde_con_otra_ip(self):
        self.s.o.ip_esperada["a"] = "192.168.7.2"
        buenas, ordenes, err = self.reiniciar(["a"], {"a": ["192.168.7.99"]})
        self.assertEqual(buenas, [])
        self.assertNotIn("destroy a", ordenes)
        self.assertIn("no han vuelto a responder en 0s: a", err)

    def test_no_fuerza_la_que_responde_justo_al_agotarse_la_espera(self):
        buenas, ordenes, err = self.reiniciar(["a"], {"a": ["", "192.168.7.2"]})
        self.assertEqual(buenas, ["a"])
        self.assertNotIn("destroy a", ordenes)
        self.assertNotIn("AVISO", err)

    def test_no_fuerza_la_que_ya_es_otra_maquina(self):
        buenas, ordenes, _ = self.reiniciar(["a"], {"a": [""]}, sustituidas=("a",))
        self.assertEqual(buenas, [])
        self.assertNotIn("destroy a", ordenes)

    def test_si_no_se_puede_volver_a_arrancar_dice_que_esta_apagada(self):
        buenas, ordenes, err = self.reiniciar(["a"], {"a": [""]}, fallan=("start a",))
        self.assertEqual(buenas, [])
        self.assertEqual(ordenes.count("start a"), 2)
        self.assertEqual(self.s.o.paradas, {"a": "apagada"})
        self.assertIn("a ha quedado apagada: no se ha podido volver a arrancar.\n       el motivo\n",
                      err)
        self.assertIn("virsh start a", err)
        self.assertNotIn("no han vuelto a responder", err)
        self.assertNotIn("se ha apagado después", err)      # no se la vuelve a esperar

    def test_si_no_se_puede_apagar_a_la_fuerza_sigue_sin_responder(self):
        buenas, _, err = self.reiniciar(["a"], {"a": [""]}, fallan=("destroy a", "start a"))
        self.assertEqual(buenas, [])
        self.assertEqual(self.s.o.paradas, {})
        self.assertIn("no han vuelto a responder en 0s: a", err)
        self.assertNotIn("ha quedado apagada", err)

    def test_la_espera_mira_el_uuid_antes_que_nada(self):
        o = self.s.o
        o.uuids["alu0000-server1"] = "uuid-de-esta"
        llamadas = []

        def virsh(*a):
            llamadas.append(a[0])
            return 0, "uuid-de-otra\n", ""
        with mock.patch.object(su, "virsh", virsh), contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(su.maquina_lista(o, "alu0000-server1"))
        self.assertEqual(llamadas, ["domuuid"])
        self.assertEqual(o.paradas, {"alu0000-server1": "eliminada"})

    def test_ni_reinicio_ni_instantanea_de_una_sustituida(self):
        o = self.s.o
        o.sustituidas.add("alu0000-server1")
        llamadas = []
        with mock.patch.object(su, "virsh", lambda *a: llamadas.append(a) or (0, "", "")), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(su.reiniciar_en_frio(o, ["alu0000-server1"]), [])
            su.apagar_con_instantanea(o, ["alu0000-server1"])
        self.assertEqual(llamadas, [])

    def test_tras_la_espera_no_se_toca_la_maquina_sustituida(self):
        o = self.s.o
        o.vm_name, o.maquina = "alu0000-server1", "server1"
        hechos = []
        with mock.patch.object(su, "comprobar_conflictos", lambda o: None), \
                mock.patch.object(su, "crear_maquina", lambda *a, **k: None), \
                mock.patch.object(su, "esperar_maquinas", lambda o, vms: True), \
                mock.patch.object(su, "sustituida", lambda o, vm: True), \
                mock.patch.object(su, "eject_cloudinit_media", lambda o, vm: hechos.append("eject")), \
                mock.patch.object(su, "reiniciar_en_frio", lambda o, vms: hechos.append("reinicio")), \
                mock.patch.object(su, "con_ficha", lambda *a: None), \
                mock.patch.object(su, "avisar_known_hosts", lambda *a: None), \
                contextlib.redirect_stdout(io.StringIO()):
            su.ejecutar_maquina(o)
        self.assertEqual(hechos, [])

    def test_sin_uuid_o_si_no_existe_no_se_da_por_sustituida(self):
        o = self.s.o
        with mock.patch.object(su, "virsh", lambda *a: (0, "otro\n", "")):
            self.assertFalse(su.sustituida(o, "alu0000-server1"))     # no se anotó
        o.uuids["alu0000-server1"] = "uuid-de-esta"
        with mock.patch.object(su, "virsh", lambda *a: (1, "", "error: failed to get domain")):
            self.assertFalse(su.sustituida(o, "alu0000-server1"))
        with mock.patch.object(su, "virsh", lambda *a: (0, "\n", "")):
            self.assertFalse(su.sustituida(o, "alu0000-server1"))
        self.assertEqual(o.paradas, {})

    def test_al_crear_el_dominio_se_anota_su_uuid(self):
        def virsh(*a):
            return (1, "", "") if a[0] == "dominfo" else (0, "1234-abcd\n", "")
        with mock.patch.object(su, "virsh", virsh), \
                mock.patch.object(su, "ejecutar_recogiendo_errores", lambda argv: (0, "")):
            su.crear_dominio(self.s.o, "alu0000-server1")
        self.assertEqual(self.s.o.uuids, {"alu0000-server1": "1234-abcd"})

    def test_un_disco_nuevo_se_anota_y_se_crea(self):
        ruta = self.s.ruta("server1.qcow2")
        lanzados = []
        with mock.patch.object(su, "ejecutar_visible", lambda argv, **_: lanzados.append(argv) or 0):
            su.crear_disco_vacio(self.s.o, ruta, "1G")
        self.assertEqual(self.s.o.discos_creados, [ruta])
        self.assertEqual(len(lanzados), 1)


if __name__ == "__main__":
    unittest.main()


class TestResumenDelCluster(unittest.TestCase):
    """ci-provision 3.0.1 escribía «(nodosBASE)» y «--eliminar ... server4BASE»
    con --base (${BASE_OPT:- …} vale BASE_OPT); lo corrigió la 3.0.2."""

    def resumen(self, *argv):
        s = Silo("--gluster-cluster", *argv)
        su.calcular_ips_cluster(s.o)
        s.o.imagen = "noble"
        with contextlib.redirect_stdout(io.StringIO()) as salida:
            su.print_summary_cluster(s.o)
        return salida.getvalue()

    def test_sin_base(self):
        texto = self.resumen()
        self.assertIn("(nodos e imagen base):", texto)
        self.assertIn("--eliminar server1 server2 server3 server4 gluster-base\n", texto)

    def test_con_base(self):
        texto = self.resumen("--prefijo", "demo", "--base", "mibase.qcow2")
        self.assertIn("(nodos):", texto)
        self.assertIn("provision --prefijo demo --eliminar server1 server2 server3 server4\n", texto)
        self.assertRegex(texto, r"IMPORTANTE: no borre /\S*/imagenesMV/mibase\.qcow2\.\n")


class TestPermisosDeLaImagenBase(unittest.TestCase):
    """La imagen cloud que se descarga (o se copia del directorio compartido)
    queda en 0644 aunque la umask sea 002: con la máquina encendida, libvirt le
    pone el grupo kvm, el de todos los alumnos."""

    def preparar(self, compartida):
        s = Silo("server1")
        self.addCleanup(s.tmp.cleanup)
        o = s.o
        o.base_img = s.ruta(su.IMAGEN_NOBLE)
        o.base_img_url = "https://ejemplo/" + su.IMAGEN_NOBLE
        o.dir_compartido = os.path.join(s.tmp.name, "compartido")
        os.makedirs(o.dir_compartido)
        if compartida:
            ruta = os.path.join(o.dir_compartido, su.IMAGEN_NOBLE)
            with open(ruta, "w") as f:
                f.write("imagen\n")
            os.chmod(ruta, 0o664)   # cp conserva el modo del original
        return o

    def bajar(self, o):
        def descargar(o, url, fichero, silencioso=False):
            with open(fichero, "w") as f:   # con la umask del proceso, como wget
                f.write("imagen\n")
            return 0
        anterior = os.umask(0o002)
        try:
            with mock.patch.object(su, "descargar", descargar), \
                    mock.patch.object(su, "verificar_suma"), \
                    contextlib.redirect_stdout(io.StringIO()):
                su.descargar_imagen_base(o)
        finally:
            os.umask(anterior)
        return su.stat.S_IMODE(os.stat(o.base_img).st_mode)

    def test_descargada_con_umask_002(self):
        self.assertEqual(self.bajar(self.preparar(compartida=False)), 0o644)

    def test_copiada_del_directorio_compartido_con_umask_002(self):
        self.assertEqual(self.bajar(self.preparar(compartida=True)), 0o644)


class TestPermisosDeLaCopiaDeUbuntuBase(unittest.TestCase):
    """El disco que se copia de ubuntu-base (664 en los servidores: cp conserva
    el modo) queda en 0644, como los que crea qemu-img."""

    def test_copia_en_0644(self):
        s = Silo("server1")
        self.addCleanup(s.tmp.cleanup)
        origen = os.path.join(s.tmp.name, "ubuntu-base.qcow2")
        su.ejecutar(["qemu-img", "create", "-q", "-f", "qcow2", origen, "1G"])
        os.chmod(origen, 0o664)
        anterior = os.umask(0o002)
        try:
            su.crear_disco_copia(s.o, s.ruta("server1.qcow2"), origen, "1G")
        finally:
            os.umask(anterior)
        self.assertEqual(su.stat.S_IMODE(os.stat(s.ruta("server1.qcow2")).st_mode), 0o644)


class TestSiNoConstaQueHayanQuedadoBien(unittest.TestCase):
    """Error 72 al final si alguna máquina esperada no consta que haya quedado bien
    configurada; 0 si todas constan, o se dan por terminadas."""

    def opciones(self, **estado):
        o = su.Opciones()
        o.prefijo_dominio, o.esperas = "alu0000", {"WAIT_TIMEOUT": 180}
        o.esperadas = ["alu0000-server%d" % i for i in (1, 2, 3, 4, 5, 6)]
        o.estado_ci = {"alu0000-server1": "done", "alu0000-server2": "asumido",
                       "alu0000-server3": "error", "alu0000-server5": "done",
                       "alu0000-server6": "done"}
        o.paradas = {"alu0000-server5": "apagada", "alu0000-server6": "eliminada"}
        o.paradas_en_espera = dict(o.paradas)
        for clave, valor in estado.items():
            setattr(o, clave, valor)
        return o

    def test_cada_caso_con_su_motivo(self):
        o = self.opciones()
        o.sustituidas = o.sustituidas_en_espera = {"alu0000-server6"}
        with self.assertRaises(su.ErrorProvision) as c:
            su.fallar_si_incompletas(o)
        self.assertEqual(c.exception.codigo, 72)
        m = c.exception.mensaje
        self.assertTrue(m.startswith(
            "La orden ha terminado, pero no consta que estas máquinas hayan quedado bien "
            "configuradas:\n"
            "  alu0000-server3: cloud-init ha terminado con errores\n"
            "  alu0000-server4: no ha terminado de configurarse en 180s\n"
            "  alu0000-server5: se ha apagado antes de terminar de configurarse\n"
            "  alu0000-server6: otra orden la ha eliminado y vuelto a crear con el mismo nombre\n"
            "Qué hacer con cada una está en los avisos de arriba. Para examinarlas por dentro:\n"),
            m)
        # Solo las que siguen encendidas (ni la apagada ni la eliminada)
        self.assertTrue(m.endswith(" diagnosis server3\n  %s diagnosis server4"
                                   % su.nombre_programa()), m)

    def test_con_prefijo_no_sugiere_diagnosis(self):
        o = self.opciones(prefijo_opt="demo")
        with self.assertRaises(su.ErrorProvision) as c:
            su.fallar_si_incompletas(o)
        self.assertNotIn("diagnosis", c.exception.mensaje)

    def test_una_sola(self):
        o = self.opciones(esperadas=["alu0000-server6"])
        with self.assertRaises(su.ErrorProvision) as c:
            su.fallar_si_incompletas(o)
        self.assertEqual(c.exception.mensaje,
                         "La orden ha terminado, pero no consta que esta máquina haya quedado "
                         "bien configurada:\n  alu0000-server6: se ha eliminado durante la espera\n"
                         "Qué hacer con cada una está en los avisos de arriba.")

    def test_todas_bien_o_dadas_por_terminadas_o_sin_esperar(self):
        su.fallar_si_incompletas(self.opciones(esperadas=["alu0000-server1",
                                                          "alu0000-server2"]))
        su.fallar_si_incompletas(self.opciones(esperadas=[]))

    def test_lo_que_pasa_tras_la_espera_no_cuenta(self):
        # Configuradas, y después una se apaga (reinicio en frío) y otra se elimina
        o = self.opciones(esperadas=["alu0000-server1", "alu0000-server2"],
                          paradas={"alu0000-server1": "apagada",
                                   "alu0000-server2": "eliminada"},
                          sustituidas={"alu0000-server2"},
                          paradas_en_espera={}, sustituidas_en_espera=set())
        su.fallar_si_incompletas(o)

    def test_examen_nodo_eliminado_tras_la_espera(self):
        o = self.opciones(esperadas=["alu0000-server1"], examen=True, con_instantanea=[],
                          paradas={"alu0000-server1": "eliminada"}, paradas_en_espera={})
        with self.assertRaises(su.ErrorProvision) as c:
            su.fallar_si_incompletas(o)
        self.assertIn("\n  alu0000-server1: eliminada mientras se creaba\n", c.exception.mensaje)

    def test_examen_sin_instantanea(self):
        o = self.opciones(esperadas=["alu0000-server1", "alu0000-server2"], examen=True,
                          con_instantanea=["alu0000-server1"],
                          notas_entrega={"alu0000-server2": "encendida y sin la instantánea "
                                                            "estado_inicial"})
        with self.assertRaises(su.ErrorProvision) as c:
            su.fallar_si_incompletas(o)
        self.assertIn("\n  alu0000-server2: encendida y sin la instantánea estado_inicial\n",
                      c.exception.mensaje)
        self.assertNotIn("server1:", c.exception.mensaje)


CHOQUE = "ERROR    internal error: pool 'boot-scratch' has asynchronous jobs running.\n"


class TestVirtInstallCuandoOtroCreaALaVez(unittest.TestCase):
    """virt-install sube la ISO de cloud-init al silo del sistema boot-scratch,
    común a todos los usuarios: si otro virt-install trabaja en él a la vez,
    libvirt lo rechaza. Basta con volver a intentarlo."""

    def setUp(self):
        self.s = Silo("server1")
        self.addCleanup(self.s.tmp.cleanup)
        self.lanzados, self.esperas = [], []
        self.definido_tras_fallo = False

    def crear(self, resultados):
        resultados = list(resultados)

        def lanzar(argv):
            self.lanzados.append(argv)
            return resultados.pop(0)

        def virsh(*a):
            if a[0] == "dominfo":
                return (0 if self.definido_tras_fallo and self.lanzados else 1, "", "")
            return (0, "1234-abcd\n", "")
        with mock.patch.object(su, "virsh", virsh), \
                mock.patch.object(su, "ejecutar_recogiendo_errores", lanzar), \
                mock.patch.object(su.time, "sleep", self.esperas.append), \
                contextlib.redirect_stdout(io.StringIO()) as salida, \
                contextlib.redirect_stderr(io.StringIO()) as errores:
            try:
                su.crear_dominio(self.s.o, "alu0000-server1")
            finally:
                self.salida, self.errores = salida.getvalue(), errores.getvalue()

    def test_si_choca_se_reintenta_y_se_crea(self):
        self.crear([(1, CHOQUE), (1, CHOQUE), (0, "")])
        self.assertEqual(len(self.lanzados), 3)
        self.assertEqual(len(self.esperas), 2)
        self.assertTrue(all(2 <= t <= 10 for t in self.esperas), self.esperas)
        self.assertEqual(self.s.o.uuids, {"alu0000-server1": "1234-abcd"})
        self.assertIn("intento 2 de 5", self.salida)
        self.assertIn("intento 3 de 5", self.salida)
        # El error de libvirt no se muestra: el reintento lo resuelve
        self.assertNotIn("boot-scratch", self.errores)

    def test_si_choca_siempre_error_38_y_repetir_la_orden(self):
        with self.assertRaises(su.ErrorProvision) as c:
            self.crear([(1, CHOQUE)] * 5)
        self.assertEqual(c.exception.codigo, 38)
        self.assertIn("repita la orden", c.exception.mensaje)
        self.assertEqual((len(self.lanzados), len(self.esperas)), (5, 4))
        # Queda anotada para que la marcha atrás la elimine si llegó a existir
        self.assertEqual(self.s.o.dominios_creados, ["alu0000-server1"])

    def test_otro_error_de_virt_install_no_se_reintenta_y_se_muestra(self):
        with self.assertRaises(su.FalloInesperado) as c:
            self.crear([(1, "ERROR    Disk /x is already in use\n")])
        self.assertEqual(c.exception.codigo, 1)
        self.assertEqual((len(self.lanzados), self.esperas), (1, []))
        self.assertIn("Disk /x is already in use", self.errores)

    def test_si_la_maquina_ha_quedado_definida_no_se_reintenta(self):
        self.definido_tras_fallo = True
        with self.assertRaises(su.FalloInesperado):
            self.crear([(1, CHOQUE), (0, "")])
        self.assertEqual((len(self.lanzados), self.esperas), (1, []))
        self.assertIn("boot-scratch", self.errores)

    def test_los_avisos_de_virt_install_se_muestran_aunque_termine_bien(self):
        self.crear([(0, "WARNING  No operating system detected\n")])
        self.assertIn("No operating system detected", self.errores)

    def test_cada_orden_espera_lo_suyo(self):
        """Dos órdenes que chocan a la vez no vuelven a esperar lo mismo: la
        espera depende del proceso (su PID), no solo del intento."""
        esperas = {}
        for pid in (4242, 4243):
            self.lanzados, self.esperas = [], []
            with mock.patch.object(su.os, "getpid", lambda pid=pid: pid):
                self.crear([(1, CHOQUE), (1, CHOQUE), (0, "")])
            esperas[pid] = self.esperas
        self.assertNotEqual(esperas[4242], esperas[4243])

    def test_la_espera_maxima_sale_del_entorno(self):
        self.s.o.esperas["REINTENTO_SECS"] = 0
        self.crear([(1, CHOQUE), (0, "")])
        self.assertEqual(self.esperas, [0])

    def test_la_espera_sale_de_la_semilla_y_varia(self):
        esperas = [su.espera_reintento(semilla, i) for semilla in range(200) for i in (1, 2, 3, 4)]
        self.assertTrue(all(2 <= t <= 10 for t in esperas))
        self.assertGreater(len({round(t) for t in esperas}), 5)
        self.assertEqual(su.espera_reintento(1234, 2), su.espera_reintento(1234, 2))
        self.assertNotEqual(su.espera_reintento(1234, 2), su.espera_reintento(1235, 2))


class TestEjecutarRecogiendoErrores(unittest.TestCase):

    def test_devuelve_el_codigo_y_los_errores(self):
        with mock.patch.object(su, "registrar", lambda *a: None):
            codigo, errores = su.ejecutar_recogiendo_errores(
                [sys.executable, "-c", "import sys; sys.stderr.write('mal\\n'); sys.exit(3)"])
        self.assertEqual((codigo, errores), (3, "mal\n"))

    def test_con_el_entorno_de_las_ordenes(self):
        """virt-install tiene que ir a qemu:///system y en inglés, como las demás
        órdenes externas (entorno_ordenes)."""
        orden = [sys.executable, "-c", "import os, sys; sys.stderr.write("
                 "os.environ.get('LC_ALL', '') + ' ' + os.environ.get('LIBVIRT_DEFAULT_URI', ''))"]
        with mock.patch.dict(os.environ, {"LC_ALL": "es_ES.UTF-8",
                                          "LIBVIRT_DEFAULT_URI": "qemu:///session"}):
            os.environ.pop("CI_PROVISION_LIBVIRT_URI", None)
            self.assertEqual(su.ejecutar_recogiendo_errores(orden), (0, "C qemu:///system"))

    def test_una_orden_que_no_existe_da_127(self):
        with mock.patch.object(su, "registrar", lambda *a: None):
            self.assertEqual(su.ejecutar_recogiendo_errores(["/no/existe/orden"])[0], 127)
