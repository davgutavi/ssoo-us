"""Los ejemplos de la documentación de usuario: las órdenes de los bloques de
código se pueden escribir tal cual (las opciones existen y casan entre sí) y
el ejemplo de salida de diagnosis es el que da el programa."""

import os
import re
import shlex
import unittest
from unittest import mock

from comun import RAIZ, su
from comun_diagnosis import USER_DATA, Claves, cd

DOCUMENTOS = ("README.md", "docs/provision.md", "docs/diagnosis.md", "PROFESORADO.md")
ORDEN = re.compile(r"^\s*ssoo-us (provision|diagnosis|acceso)\b(.*)$")

# Los marcadores de los ejemplos, con un valor que el alumno podría escribir
MARCADORES = (("XXX", "122"), ("YYY", "5"), ("SU_USUARIO", "alu0000"))


def bloques_de_codigo(doc):
    """Los bloques ``` del documento, cada uno como lista de (línea, texto)."""
    bloque = None
    with open(os.path.join(RAIZ, doc), encoding="utf-8") as f:
        for n, linea in enumerate(f, 1):
            if linea.lstrip().startswith("```"):
                if bloque is not None:
                    yield bloque
                bloque = [] if bloque is None else None
            elif bloque is not None:
                bloque.append((n, linea.rstrip("\n")))


def ejemplos(doc):
    """(línea, subcomando, argumentos) de las órdenes de ejemplo. Se dejan
    fuera las sinopsis («[opciones] MAQUINA [IP]»)."""
    for n, linea in [x for bloque in bloques_de_codigo(doc) for x in bloque]:
        m = ORDEN.match(linea)
        if not m:
            continue
        resto = re.sub(r"\s+(#.*|\(.*\))$", "", m.group(2))
        if "[" in resto or re.search(r"\b[A-Z]{4,}\b", resto.replace("XXX", "").replace(
                "YYY", "").replace("SU_USUARIO", "")):
            continue
        for marcador, valor in MARCADORES:
            resto = resto.replace(marcador, valor)
        yield n, m.group(1), shlex.split(resto)


def todos_los_ejemplos():
    return [(doc, n, sub, args) for doc in DOCUMENTOS for n, sub, args in ejemplos(doc)]


def opciones_de_provision(argv):
    o = su.Opciones({"HOME": "/home/alu0000"})
    o.usuario = "alu0000"
    # «--ssh-pass -» la pediría por teclado
    with mock.patch.object(su, "leer_contrasena", return_value="secreta"):
        su.analizar_opciones(o, list(argv))
    su.validar_opciones(o)
    su.calcular_derivados(o)
    return o


class TestOrdenesDeEjemplo(unittest.TestCase):

    def test_se_encuentran_los_ejemplos(self):
        # Si cambia el formato de los documentos, que no pase en blanco
        por_subcomando = {}
        for _, _, sub, _ in todos_los_ejemplos():
            por_subcomando[sub] = por_subcomando.get(sub, 0) + 1
        self.assertGreaterEqual(por_subcomando.get("provision", 0), 30)
        self.assertGreaterEqual(por_subcomando.get("diagnosis", 0), 3)
        self.assertGreaterEqual(por_subcomando.get("acceso", 0), 2)

    def test_las_sinopsis_se_dejan_fuera(self):
        self.assertNotIn(["[opciones]", "MAQUINA", "[IP]"],
                         [args for _, _, _, args in todos_los_ejemplos()])

    def test_provision_acepta_cada_orden(self):
        for doc, n, sub, args in todos_los_ejemplos():
            if sub != "provision" or not args:   # sin argumentos, el asistente
                continue
            with self.subTest(ejemplo="%s:%d" % (doc, n)):
                try:
                    opciones_de_provision(args)
                except su.ErrorProvision as e:
                    self.fail("%s (error %d): %s" % (" ".join(args), e.codigo, e.mensaje))

    def test_diagnosis_y_acceso_aceptan_cada_orden(self):
        analizadores = {"diagnosis": su.analizar_argumentos,
                        "acceso": su.analizar_argumentos_acceso}
        for doc, n, sub, args in todos_los_ejemplos():
            if sub in analizadores:
                with self.subTest(ejemplo="%s:%d" % (doc, n)):
                    try:
                        analizadores[sub](args)
                    except su.ErrorDeUso as e:
                        self.fail("%s: %s" % (" ".join(args), e))


class TestSalidaDeEjemploDeDiagnosis(unittest.TestCase):
    """El ejemplo de «Cómo leer el resultado»: user-data con las comillas
    curvas que deja copiar del PDF en la línea 4."""

    def salida_real(self):
        texto = USER_DATA.format(clave=Claves.publica("sin_frase")).replace(
            "['ALL=(ALL) NOPASSWD:ALL']", "[‘ALL=(ALL) NOPASSWD:ALL’]")
        rs, _ = cd.comprobar_texto("user-data", texto.encode("utf-8"))
        errores = [r for r in rs if r.estado == cd.ERROR]
        lineas = ["ARCHIVOS DE CLOUD-INIT"] + cd.formatear_resultado(cd.ok("Existe user-data"))
        for r in errores:
            lineas += cd.formatear_resultado(r)
        return lineas

    def bloque_del_ejemplo(self, doc):
        for bloque in bloques_de_codigo(doc):
            lineas = [linea for _, linea in bloque]
            if lineas and lineas[0] == "ARCHIVOS DE CLOUD-INIT":
                return lineas
        return []

    def test_coincide_con_el_programa(self):
        real = self.salida_real()
        for doc in ("README.md", "docs/diagnosis.md"):
            with self.subTest(doc=doc):
                ejemplo = self.bloque_del_ejemplo(doc)
                self.assertTrue(ejemplo, "no se encuentra el ejemplo en " + doc)
                self.assertEqual(ejemplo, real)


if __name__ == "__main__":
    unittest.main()
