"""Formato de la salida, código de salida y opciones."""

import contextlib
import io
import os
import re
import subprocess
import tempfile
import unittest
from unittest import mock

import falso_libvirt as fl
from comun_diagnosis import (META_DATA, NETWORK_CONFIG, SCRIPT, USER_DATA, Claves, cd, escribir,
                   leer, necesita_yaml)


class TestFormato(unittest.TestCase):

    def test_ok_en_una_linea(self):
        r = cd.ok("Existe user-data", arreglo="nada", seccion="preliminar")
        self.assertEqual(cd.formatear_resultado(r), ["  OK     Existe user-data"])

    def test_error_completo(self):
        r = cd.error("La clave no es la del servidor", fallo="B5", detalle=["huella"],
                     efecto="no entrará.", arreglo="cópiela.", seccion="preliminar")
        self.assertEqual(cd.formatear_resultado(r), [
            "  ERROR  La clave no es la del servidor [B5]",
            "         huella",
            "         Efecto: no entrará.",
            "         Cómo arreglarlo: cópiela.",
            "         Manual: sección 5.4.1 (Pasos preliminares)",
        ])

    def test_sin_arreglo_si_solo_se_senala(self):
        r = cd.aviso("Algo", arreglo="hágalo así.")
        with mock.patch.object(cd, "MOSTRAR_ARREGLO", False):
            self.assertEqual(cd.formatear_resultado(r), ["  AVISO  Algo"])

    def test_lineas_largas_con_sangria(self):
        r = cd.error("x" * 10, efecto=" ".join(["palabra"] * 30))
        lineas = cd.formatear_resultado(r)
        self.assertTrue(all(len(l) <= cd.ANCHO for l in lineas))
        self.assertTrue(all(l.startswith(" " * 9) for l in lineas[1:]))

    def test_todas_las_secciones_citadas_existen(self):
        citadas = set(re.findall(r'seccion="([^"]+)"', leer(SCRIPT)))
        citadas |= set(re.findall(r'"([a-z-]+)",\s*"meta-data": "', leer(SCRIPT)))
        self.assertTrue(citadas)
        for clave in citadas | set(cd.SECCION_DE.values()):
            self.assertIn(clave, cd.SECCIONES)

    def test_la_faq_se_cita_sin_numeros(self):
        # La 4.4.0 del manual renumeró la FAQ y las referencias quedaron mal
        for clave, texto in cd.SECCIONES.items():
            self.assertEqual(clave.startswith("faq-"), texto.startswith("FAQ, "), clave)
        self.assertEqual(re.findall(r"(?:FAQ|apartado) B\.\d", leer(SCRIPT)), [])

    def test_cada_herramienta_cita_su_fallo_de_publickey(self):
        # diagnosis (hecha a mano, no ha llegado a funcionar): N3; acceso (ya entraba): P4
        self.assertIn("fallo N3", cd.SECCIONES["faq-user-data"])
        self.assertIn("fallo P4", cd.SECCIONES["faq-publickey"])
        src = os.path.join(os.path.dirname(SCRIPT), "src")
        for nombre in sorted(os.listdir(src)):
            if nombre.startswith("diagnosis") and nombre != "diagnosis_textos.py":
                self.assertNotIn('"faq-publickey"', leer(os.path.join(src, nombre)), nombre)
        self.assertNotIn('"faq-user-data"', leer(os.path.join(src, "acceso.py")))

    def test_resumen_y_codigo(self):
        informe = cd.Informe()
        informe.bloque("Uno", [cd.ok("a"), cd.aviso("b")])
        self.assertEqual(informe.codigo_salida(), 0)
        self.assertIn("ningún ERROR y 1 AVISO", cd.formatear_informe(informe)[-1])
        informe.bloque("Dos", [cd.error("c"), cd.omitida("d")])
        self.assertEqual(informe.codigo_salida(), 1)
        self.assertIn("1 ERROR, 1 AVISO", cd.formatear_informe(informe)[-1])

    def test_arreglo_por_pasos(self):
        orden = "virt-install " + " ".join(["--opcion=valor"] * 20)
        r = cd.error("Mal", arreglo=["1. Haga esto:", "$ " + orden, "2. Y esto."])
        lineas = cd.formatear_resultado(r)
        self.assertEqual(lineas[1], " " * 9 + "Cómo arreglarlo:")
        # La orden, entera en una línea (para copiarla), aunque pase del ancho
        self.assertIn(" " * 14 + orden, lineas)
        self.assertEqual(cd.texto_del_arreglo(r.arreglo),
                         "1. Haga esto:\n%s\n2. Y esto." % orden)

    def test_ok_con_detalle(self):
        r = cd.ok("La orden que ejecutó:", detalle=["virt-install --name=x"])
        self.assertEqual(cd.formatear_resultado(r)[1], " " * 9 + "virt-install --name=x")

    def test_pasos_con_los_nombres_del_alumno(self):
        with mock.patch.dict(cd.CONTEXTO, {"uvus": "alu0000", "maquina": "server2",
                                           "ip": "192.168.7.3"}, clear=True):
            pasos = cd.pasos_rehacer("Corrija user-data.")
        self.assertEqual(pasos[1], "1. Corrija user-data.")
        self.assertIn("$ virsh destroy alu0000-server2", pasos)
        self.assertIn("$ qemu-img create server2.qcow2 -f qcow2 -b %s -F qcow2 40G"
                      % cd.IMAGEN_NOBLE, pasos)
        self.assertIn("$ ssh-keygen -R 192.168.7.3", pasos)
        self.assertIn("$ " + cd.orden_virt_install("alu0000", "server2"), pasos)
        with mock.patch.dict(cd.CONTEXTO, {}, clear=True):
            self.assertIn("$ virsh destroy SU_USUARIO-serverX", cd.pasos_rehacer())

    def test_pasos_enteros_una_sola_vez(self):
        rs = [cd.error("Primero", arreglo=cd.pasos_rehacer()),
              cd.error("Segundo", arreglo=cd.pasos_rehacer("Corrija network-config.")),
              cd.error("Tercero", arreglo=cd.pasos_rehacer())]
        cd.compactar_rehacer(rs)
        self.assertIsInstance(rs[0].arreglo, cd.PasosRehacer)
        self.assertTrue(rs[1].arreglo.startswith("Corrija network-config. Después, vuelva"))
        self.assertIn("«Primero»", rs[1].arreglo)
        self.assertTrue(rs[2].arreglo.startswith("Vuelva a crear"))

    def test_todos_los_errores_y_avisos_dicen_como_arreglarlo(self):
        import ast
        sin = []
        for nodo in ast.walk(ast.parse(leer(SCRIPT))):
            if (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name)
                    and nodo.func.id in ("error", "aviso")
                    and "arreglo" not in {k.arg for k in nodo.keywords}):
                sin.append(nodo.lineno)
        self.assertEqual(sin, [], "error() o aviso() sin arreglo en las líneas %s" % sin)

    def test_omitida_no_cuenta(self):
        informe = cd.Informe()
        informe.bloque("Uno", [cd.omitida("d")])
        self.assertEqual(informe.codigo_salida(), 0)


class TestOpciones(unittest.TestCase):

    def test_maquina(self):
        for arg in ("server3", "3", "alu0000-server3"):
            self.assertEqual(cd.normalizar_maquina(arg, "alu0000"), "server3")

    def test_ip(self):
        self.assertEqual(str(cd.analizar_argumentos(["--ip", "192.168.7.9"])["ip"]),
                         "192.168.7.9")
        self.assertEqual(str(cd.analizar_argumentos(["--ip=192.168.7.9"])["ip"]),
                         "192.168.7.9")

    def test_errores_de_uso(self):
        for argv in (["--ip"], ["--ip", "nada"], ["--antes", "--acceso"],
                     ["-noautoconsole"], ["server1", "server2"]):
            with self.assertRaises(cd.ErrorDeUso):
                cd.analizar_argumentos(argv)

    def ejecutar_main(self, argv, por_main=False):
        """diagnosis(argv) o, con por_main, la orden entera (main), sin tocar
        las señales del proceso de los tests."""
        salida, errores = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(errores), \
                mock.patch.object(cd, "terminar_con_las_senales", lambda: None):
            codigo = cd.main(["diagnosis"] + argv) if por_main else cd.diagnosis(argv)
        return codigo, salida.getvalue(), errores.getvalue()

    def test_version_y_ayuda(self):
        self.assertEqual(self.ejecutar_main(["--version"])[:2],
                         (0, "ssoo-us %s\n" % cd.VERSION))
        codigo, salida, _ = self.ejecutar_main(["--ayuda"])
        self.assertEqual(codigo, 0)
        self.assertIn("Uso: ssoo-us diagnosis", salida)
        self.assertNotIn("prompt", salida.lower())

    def test_opcion_desconocida(self):
        codigo, _, errores = self.ejecutar_main(["--nada"])
        self.assertEqual(codigo, 2)
        self.assertIn("ssoo-us diagnosis -h", errores)

    def preparar_alumno(self, home):
        """Un alumno que lo ha hecho todo bien: claves, silo, red, imagen,
        disco y los tres archivos. Devuelve la conexión simulada."""
        os.mkdir(os.path.join(home, ".ssh"), 0o700)
        silo = os.path.join(home, "imagenesMV")
        os.mkdir(silo)
        Claves.preparar()
        with open(Claves.sin_frase, "rb") as f:
            escribir(os.path.join(home, ".ssh", "id_rsa"), f.read(), 0o600)
        escribir(os.path.join(home, ".ssh", "id_rsa.pub"), Claves.publica("sin_frase"))
        escribir(os.path.join(silo, "user-data"),
                 USER_DATA.format(clave=Claves.publica("sin_frase")))
        escribir(os.path.join(silo, "meta-data"), META_DATA)
        escribir(os.path.join(silo, "network-config"), NETWORK_CONFIG)
        base = os.path.join(silo, cd.IMAGEN_NOBLE)
        for args in (["-f", "qcow2", base, "3758096384"],
                     [os.path.join(silo, "server1.qcow2"), "-f", "qcow2", "-b",
                      cd.IMAGEN_NOBLE, "-F", "qcow2", "40G"]):
            subprocess.run(["qemu-img", "create", "-q"] + args, check=True)
        os.chmod(base, 0o644)
        os.chmod(os.path.join(silo, "server1.qcow2"), 0o644)
        return silo, fl.Conexion(
            silos=[fl.Silo("alu0000-imagenesMV", silo,
                           volumenes=[fl.Volumen(cd.IMAGEN_NOBLE)])],
            redes=[fl.Red("alu0000-red")],
            dominios=[fl.Dominio("zzz9999-server1", ["/home/zzz9999/server1.qcow2"])])

    def ejecutar_en(self, home, silo, conn, argv=(), puerto="sin ruta", ping=False,
                    ssh=(255, "", "Permission denied (publickey).\n"), disco=None,
                    por_main=False):
        """main() en el silo, con libvirt, la red, ssh y guestfish simulados."""
        entorno = {"HOME": home, "CI_DIAGNOSIS_USUARIO": "alu0000"}
        anterior = os.getcwd()
        disco = disco or ({}, None, cd.error("guestfish simulado: sin disco"))
        try:
            os.chdir(silo)
            with mock.patch.dict(os.environ, entorno), fl.instalado(conn), \
                    mock.patch.object(cd, "responde_ping", return_value=ping), \
                    mock.patch.object(cd, "probar_puerto", return_value=puerto), \
                    mock.patch.object(cd, "_ssh", return_value=ssh), \
                    mock.patch.object(cd, "leer_disco", return_value=disco):
                return self.ejecutar_main(list(argv), por_main)
        finally:
            os.chdir(anterior)

    @necesita_yaml
    def test_de_principio_a_fin(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)
            codigo, salida, _ = self.ejecutar_en(home, silo, conn)
        self.assertEqual(codigo, 0, salida)
        self.assertIn("máquina: alu0000-server1", salida)
        self.assertIn("Resultado: todo correcto.", salida)
        self.assertNotIn("ERROR", salida)
        self.assertNotIn("\033[", salida)
        self.assertTrue(conn.cerrada)
        orden = [l for l in salida.splitlines() if l and l == l.upper() and l[0].isalpha()]
        self.assertEqual(orden, ["ENTORNO COMPARTIDO", "DIRECTORIO Y SILO", "RED",
                                 "IMAGEN Y DISCO", "ARCHIVOS DE CLOUD-INIT", "CLAVES SSH",
                                 "NOMBRES LIBRES", "PERMISOS"])

    @necesita_yaml
    def test_con_errores_sale_con_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)
            conn.redes = []
            codigo, salida, _ = self.ejecutar_en(home, silo, conn)
        self.assertEqual(codigo, 1)
        self.assertIn("No existe la red alu0000-red", salida)

    def test_la_maquina_ya_existe(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)
            conn.dominios.append(fl.Dominio("alu0000-server1",
                                            [os.path.join(silo, "server1.qcow2")]))
            codigo, salida, _ = self.ejecutar_en(home, silo, conn, ["server1"])
        self.assertEqual(codigo, 1)
        self.assertIn("La máquina ya existe", salida)
        self.assertIn("(--acceso)", salida)

    def con_maquina(self, home, **kw):
        silo, conn = self.preparar_alumno(home)
        kw.setdefault("red", "alu0000-red")
        conn.dominios.append(fl.Dominio("alu0000-server1",
                                        [os.path.join(silo, "server1.qcow2")], **kw))
        return silo, conn

    @necesita_yaml
    def test_acceso_puede_entrar(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home, activo=True)
            codigo, salida, _ = self.ejecutar_en(home, silo, conn, puerto="abierto",
                                                 ping=True, ssh=(0, "", ""))
        self.assertEqual(codigo, 0, salida)
        self.assertIn("Modo: revisión de la máquina ya creada (--acceso)", salida)
        self.assertIn("IP 192.168.7.2 (de network-config)", salida)
        self.assertIn("Puede entrar", salida)
        self.assertIn("no hace falta revisarlo, puede entrar", salida)
        # Los cinco bloques, en este orden, también cuando puede entrar
        bloques = [l for l in salida.splitlines() if re.match(r"^\d\. ", l)]
        self.assertEqual(bloques, ["1. MÁQUINA Y RED", "2. DISCO", "3. CLAVES SSH Y ACCESO",
                                   "4. ORDEN DE VIRT-INSTALL",
                                   "5. ARCHIVOS DE CLOUD-INIT (EN EL SILO)"])

    @necesita_yaml
    def test_acceso_encendida_sin_entrar_pide_apagarla(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home, activo=True)
            codigo, salida, _ = self.ejecutar_en(home, silo, conn, puerto="abierto", ping=True)
        self.assertEqual(codigo, 1)
        self.assertIn("rechaza su clave", salida)
        self.assertIn("virsh shutdown alu0000-server1", salida)
        self.assertIn("ORDEN DE VIRT-INSTALL", salida)

    @necesita_yaml
    def test_acceso_apagada_lee_el_disco(self):
        from test_diagnosis_acceso import disco_bueno
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home)
            codigo, salida, _ = self.ejecutar_en(
                home, silo, conn, disco=(disco_bueno(), ["alu0000-server1"], None))
        self.assertIn("disco leído", salida)
        self.assertIn("La máquina tiene su clave", salida)
        self.assertIn("la máquina está apagada", salida)
        self.assertEqual(codigo, 0, salida)

    class Desaparecida(fl.Dominio):
        """Una máquina que su dueño elimina después de que se haya listado."""
        def isActive(self):
            raise fl.libvirtError("Domain not found: no domain with matching uuid", 42)

    class SinConexion(fl.Dominio):
        """Una máquina por la que se pregunta cuando la conexión se ha cortado."""
        def isActive(self):
            raise fl.libvirtError("Cannot write data: Broken pipe", 38)

    @necesita_yaml
    def test_acceso_con_una_maquina_ajena_que_desaparece(self):
        # Otro alumno elimina su máquina mientras se recorren las del servidor
        from test_diagnosis_acceso import disco_bueno
        Desaparecida = self.Desaparecida
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home)
            conn.dominios.insert(0, Desaparecida("zzz9999-server2", ["/home/zzz9999/s2.qcow2"]))
            codigo, salida, _ = self.ejecutar_en(
                home, silo, conn, disco=(disco_bueno(), ["alu0000-server1"], None))
        self.assertIn("La máquina tiene su clave", salida)
        self.assertEqual(codigo, 0, salida)

    @necesita_yaml
    def test_tras_una_maquina_que_desaparece_se_siguen_mirando_las_demas(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home)
            disco = os.path.join(silo, "server1.qcow2")
            conn.dominios[-1:-1] = [self.Desaparecida("zzz9999-server2", ["/x.qcow2"]),
                                    fl.Dominio("zzz9999-server3", [disco], activo=True)]
            codigo, salida, _ = self.ejecutar_en(home, silo, conn)
        self.assertIn("El disco lo está usando la máquina encendida zzz9999-server3",
                      " ".join(salida.split()))
        self.assertEqual(codigo, 1, salida)

    @necesita_yaml
    def test_si_se_corta_la_conexion_no_se_da_por_buena(self):
        # Por la orden entera: el fallo de libvirt llega al alumno como tal, con el 2
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home)
            disco = os.path.join(silo, "server1.qcow2")
            conn.dominios.insert(0, self.SinConexion("zzz9999-server3", [disco], activo=True))
            codigo, salida, errores = self.ejecutar_en(home, silo, conn, por_main=True)
        self.assertEqual(codigo, 2, salida)
        self.assertIn("ssoo-us diagnosis: la revisión no ha podido terminar por un fallo de "
                      "la herramienta (libvirtError: Cannot write data: Broken pipe).", errores)
        self.assertNotIn("Traceback", errores)

    def test_un_fallo_de_libvirt_al_listar_da_el_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)

            def falla(flags=0):
                raise fl.libvirtError("internal error: client socket is closed")
            conn.listAllDomains = falla
            codigo, _, errores = self.ejecutar_en(home, silo, conn, ["server1"], por_main=True)
        self.assertEqual(codigo, 2)
        self.assertIn("(libvirtError: internal error: client socket is closed)", errores)
        self.assertIn("Avise al profesor", errores)
        self.assertNotIn("Traceback", errores)

    @necesita_yaml
    def test_acceso_sin_ip(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home, activo=True)
            escribir(os.path.join(silo, "meta-data"),
                     META_DATA.replace("server1", "server2"))
            codigo, salida, _ = self.ejecutar_en(home, silo, conn, ["server1"])
            self.assertIn("Indíquela con --ip", salida)
            codigo, salida, _ = self.ejecutar_en(home, silo, conn,
                                                 ["server1", "--ip", "192.168.7.5"],
                                                 puerto="abierto", ssh=(0, "", ""))
        self.assertIn("IP 192.168.7.5 (de --ip)", salida)
        self.assertEqual(codigo, 0, salida)

    @necesita_yaml
    def test_acceso_con_eth0_prueba_la_ip(self):
        # Visto en avantasia (fase b, B.4): con eth0 decía que meta-data era de otra máquina
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home, activo=True)
            escribir(os.path.join(silo, "network-config"),
                     NETWORK_CONFIG.replace("enp1s0", "eth0"))
            _, salida, _ = self.ejecutar_en(home, silo, conn, puerto="sin respuesta")
        self.assertIn("IP 192.168.7.2 (de network-config)", salida)
        self.assertIn("Connection timed out", salida)
        self.assertNotIn("de otra máquina", salida)

    @necesita_yaml
    def test_acceso_con_la_imagen_base_movida(self):
        # B3 visto en avantasia (6-nov): guestfish no podía leer el disco y la
        # herramienta culpaba a libguestfs
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home)
            os.rename(os.path.join(silo, cd.IMAGEN_NOBLE), os.path.join(silo, "movida.img"))
            codigo, salida, _ = self.ejecutar_en(home, silo, conn)
        self.assertEqual(codigo, 1)
        self.assertIn("No está la imagen de la que depende el disco", salida)
        self.assertNotIn("avise al profesor", salida)

    def test_acceso_sin_maquina(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)
            os.remove(os.path.join(silo, "meta-data"))
            codigo, _, errores = self.ejecutar_en(home, silo, conn, ["--acceso"])
        self.assertEqual(codigo, 2)
        self.assertIn("indique qué máquina", errores)

    def test_sin_libvirt(self):
        with mock.patch.dict("sys.modules", {"libvirt": None}):
            codigo, _, errores = self.ejecutar_main([])
        self.assertEqual(codigo, 2)
        self.assertIn("avise al profesor", errores)


    # --- Desde cualquier directorio (1.4.0) ---

    def plano(self, salida):
        """El informe parte las líneas largas: para buscar frases enteras."""
        return " ".join(salida.split())

    @necesita_yaml
    def test_desde_el_home_con_nombre_revisa_el_silo(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)
            codigo, salida, _ = self.ejecutar_en(home, home, conn, ["server1"])
        self.assertEqual(codigo, 0, salida)
        self.assertIn("Se revisa ~/imagenesMV (usted está en ~).\n"
                      "Las órdenes de las soluciones son para ese directorio: antes, "
                      "cd ~/imagenesMV\n", salida)
        self.assertIn("%s es su silo alu0000-imagenesMV" % silo, self.plano(salida))
        self.assertIn("Resultado: todo correcto.", salida)

    @necesita_yaml
    def test_desde_cualquier_sitio_sin_nombre_saca_la_maquina_del_silo(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            self.preparar_alumno(home)
            otro = os.path.join(home, "apuntes", "tema5")
            os.makedirs(otro)
            codigo, salida, _ = self.ejecutar_en(home, otro, self.conn_de(home))
        self.assertEqual(codigo, 0, salida)
        self.assertIn("máquina: alu0000-server1", salida)
        self.assertIn("Se revisa ~/imagenesMV (usted está en ~/apuntes/tema5).", salida)

    def conn_de(self, home):
        return fl.Conexion(
            silos=[fl.Silo("alu0000-imagenesMV", os.path.join(home, "imagenesMV"),
                           volumenes=[fl.Volumen(cd.IMAGEN_NOBLE)])],
            redes=[fl.Red("alu0000-red")])

    @necesita_yaml
    def test_acceso_desde_el_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home)
            _, salida, _ = self.ejecutar_en(home, home, conn, ["server1"])
        self.assertIn("(--acceso)", salida)
        self.assertIn("Se revisa ~/imagenesMV (usted está en ~).", salida)
        # Los archivos de cloud-init, los del silo
        self.assertIn("OK     Existe user-data", salida)
        self.assertIn("OK     IP 192.168.7.2: de su red y fuera del DHCP", salida)

    @necesita_yaml
    def test_archivos_fuera_del_silo_se_revisan_ahi_con_el_b2(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            _, conn = self.preparar_alumno(home)
            # El alumno ha escrito user-data en su directorio personal
            escribir(os.path.join(home, "user-data.txt"), "#cloud-config\n")
            codigo, salida, _ = self.ejecutar_en(home, home, conn, ["server1"])
        self.assertEqual(codigo, 1)
        self.assertNotIn("Se revisa", salida)
        self.assertIn("Está en su directorio personal, no en su silo", salida)

    @necesita_yaml
    def test_una_copia_de_vim_no_cuenta_como_archivo_de_cloud_init(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            _, conn = self.preparar_alumno(home)
            escribir(os.path.join(home, ".user-data.swp"), "basura\n")
            codigo, salida, _ = self.ejecutar_en(home, home, conn, ["server1"])
        self.assertEqual(codigo, 0, salida)
        self.assertIn("Se revisa ~/imagenesMV (usted está en ~).", salida)

    @necesita_yaml
    def test_con_el_silo_automatico_en_el_home_tambien_revisa_imagenesMV(self):
        # virt-install crea un silo sobre el home de muchos alumnos (manual, 5.2)
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            _, conn = self.preparar_alumno(home)
            conn.silos.append(fl.Silo("alu0000", home))
            codigo, salida, _ = self.ejecutar_en(home, home, conn, ["server1"])
        self.assertIn("Se revisa ~/imagenesMV (usted está en ~).", salida)

    @necesita_yaml
    def test_un_silo_con_otro_nombre_se_encuentra_desde_el_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)
            mio = os.path.join(home, "ImagenesMV")
            os.rename(silo, mio)
            conn.silos = [fl.Silo("alu0000-imagenesMV", mio,
                                  volumenes=[fl.Volumen(cd.IMAGEN_NOBLE)])]
            codigo, salida, _ = self.ejecutar_en(home, home, conn, ["server1"])
        self.assertEqual(codigo, 0, salida)
        self.assertIn("Se revisa ~/ImagenesMV (usted está en ~).", salida)
        self.assertNotIn("no tiene silo", salida)

    @necesita_yaml
    def test_un_silo_fuera_de_imagenesMV_se_revisa_donde_esta(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)
            mio = os.path.join(home, "mis-maquinas")
            os.rename(silo, mio)
            conn.silos = [fl.Silo("otro-nombre", mio, volumenes=[fl.Volumen(cd.IMAGEN_NOBLE)])]
            codigo, salida, _ = self.ejecutar_en(home, mio, conn)
            # Y desde un subdirectorio suyo, ese silo (no ~/imagenesMV)
            sub = os.path.join(mio, "borradores")
            os.mkdir(sub)
            _, salida_sub, _ = self.ejecutar_en(home, sub, conn)
        self.assertIn(codigo, (0, 1))
        self.assertNotIn("Se revisa", salida)
        self.assertNotIn("no tiene silo", salida)
        self.assertIn("El silo de %s se llama otro-nombre" % mio, self.plano(salida))
        self.assertIn("Se revisa ~/mis-maquinas (usted está en ~/mis-maquinas/borradores).",
                      salida_sub)

    @necesita_yaml
    def test_desde_imagenesMV_sin_silo_de_libvirt_es_como_antes(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)
            for nombre in ("user-data", "meta-data", "network-config"):
                os.remove(os.path.join(silo, nombre))
            conn.silos = []
            codigo, salida, _ = self.ejecutar_en(home, silo, conn, ["server1"])
        self.assertEqual(codigo, 1)
        self.assertNotIn("Se revisa", salida)
        self.assertIn("El directorio actual (%s) no es un silo" % silo, self.plano(salida))

    @necesita_yaml
    def test_imagenesMV_sin_silo_de_libvirt_desde_el_home_no_dice_directorio_actual(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.preparar_alumno(home)
            conn.silos = []
            _, salida, _ = self.ejecutar_en(home, home, conn, ["server1"])
        self.assertIn("Se revisa ~/imagenesMV (usted está en ~).", salida)
        self.assertIn("El directorio %s no es un silo" % silo, self.plano(salida))
        self.assertNotIn("El directorio actual", salida)

    def test_sin_silo_avisa_y_revisa_el_directorio_actual(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            conn = fl.Conexion(redes=[fl.Red("alu0000-red")])
            codigo, salida, _ = self.ejecutar_en(home, home, conn, ["server1"])
        self.assertEqual(codigo, 1)
        self.assertIn("AVISO: no tiene silo (~/imagenesMV, sección 5.2 del manual, «Silo»): se "
                      "revisa el directorio actual (~).", salida)
        self.assertIn("mkdir ~/imagenesMV", salida)

    def test_con_el_directorio_actual_borrado_se_usa_el_home(self):
        with mock.patch.object(cd.os, "getcwd", side_effect=FileNotFoundError(2, "x")):
            self.assertEqual(cd.directorio_actual("/home/alu0000"), "/home/alu0000")
        self.assertEqual(cd.directorio_actual("/home/alu0000"), os.getcwd())

    @necesita_yaml
    def test_si_libvirt_no_deja_listar_los_silos_acceso_sigue(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo, conn = self.con_maquina(home)
            with mock.patch.object(conn, "listAllStoragePools",
                                   side_effect=Exception("sin permiso"), create=True):
                codigo, salida, _ = self.ejecutar_en(home, silo, conn, ["server1"])
        self.assertIn(codigo, (0, 1))
        self.assertIn("1. MÁQUINA Y RED", salida)

    def test_directorio_a_revisar(self):
        class S:
            def __init__(self, nombre, ruta):
                self.nombre, self.real = nombre, os.path.realpath(ruta)
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            silo = os.path.join(home, "imagenesMV")
            otro = os.path.join(home, "otro")
            for d in (silo, otro):
                os.mkdir(d)
            elegir = lambda silos, actual: cd.directorio_a_revisar(silos, "alu0000", home,
                                                                   actual)[0]
            # Desde el silo y desde otro silo: el mismo directorio
            self.assertEqual(elegir([S("a", silo)], silo), silo)
            self.assertEqual(elegir([S("b", otro)], otro), otro)
            # Desde dentro del silo, el silo
            dentro = os.path.join(silo, "cloudinit-alu0000-server1")
            os.mkdir(dentro)
            self.assertEqual(elegir([S("a", silo)], dentro), silo)
            # ~/imagenesMV sin silo de libvirt: se revisa igual (el bloque lo dirá)
            self.assertEqual(elegir([], home), silo)
            # Un nombre mal escrito cuenta; una copia de vim, no
            escribir(os.path.join(otro, "Meta_Data.yaml"), "x\n")
            self.assertEqual(elegir([], otro), otro)
            os.remove(os.path.join(otro, "Meta_Data.yaml"))
            escribir(os.path.join(otro, ".meta-data.swp"), "x\n")
            self.assertEqual(elegir([], otro), silo)
            # Desde un subdirectorio de otro silo suyo, ese silo y no ~/imagenesMV
            borradores = os.path.join(otro, "borradores")
            os.mkdir(borradores)
            self.assertEqual(elegir([S("a", silo), S("b", otro)], borradores), otro)
            # Los silos de otros usuarios, o sobre /, no cuentan como suyos
            os.rmdir(dentro)
            os.rmdir(silo)
            # Sin ~/imagenesMV ni <uvus>-imagenesMV: el único silo de su home
            self.assertEqual(elegir([S("raro", otro), S("raiz", "/")], home), otro)
            os.rmdir(borradores)
            os.remove(os.path.join(otro, ".meta-data.swp"))
            os.rmdir(otro)
            self.assertEqual(elegir([S("raiz", "/"), S("zzz9999-imagenesMV", "/tmp")], home),
                             home)

if __name__ == "__main__":
    unittest.main()
