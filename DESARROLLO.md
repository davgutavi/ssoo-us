# Desarrollo de ssoo-us

Esta guía es para quien modifique la herramienta. Si es alumno de la
asignatura, no necesita nada de esto: lea el [README](README.md).

`ssoo-us` tiene tres subcomandos:

- `provision` crea, lista y elimina las máquinas virtuales de las prácticas
  (máquina suelta, GlusterFS, la infraestructura de los controles, `--listar`,
  `--eliminar`, `--eliminar-todo` y el asistente `--menu`). Parte de
  `ci-provision.sh` 3.0.4, con su misma interfaz, sus mensajes y sus códigos de
  salida, salvo las [diferencias deliberadas](#diferencias-deliberadas-con-ci-provision).
- `diagnosis` revisa una máquina creada a mano y sus archivos de cloud-init
  (`--antes` y `--acceso`). Parte de `ci-diagnosis` 1.1.0, con sus mismos
  mensajes y códigos de salida, salvo las
  [diferencias deliberadas](#diferencias-deliberadas-con-ci-diagnosis).
- `acceso` dice por qué no se puede entrar por `ssh` en una máquina y cómo
  arreglarlo. Es propio de `ssoo-us`; sus tests están en
  `tests/test_acceso_maquina.py` (ver «Tests unitarios»).

Los tres han pasado sus baterías de pruebas en los servidores de la asignatura
(ver «Pruebas en un servidor de la asignatura»).

## Estructura

El programa que se distribuye (`ssoo-us`) **se genera**, no se edita a mano. El
código vive en `src/`, en fragmentos de un único programa:

```
src/base.py       Importaciones, versión, lo que comparten provision y diagnosis
                  (imagen de Ubuntu, interfaz y DNS de las máquinas), ejecutar()
                  (órdenes externas de provision) y leer_bytes()
src/registro.py   El registro de provision (~/.cache/ssoo-us/provision.log):
                  abrir_registro(), registrar() y cerrar_registro()
src/red.py        provision: red virtual (XML de libvirt y aritmética de IPv4)
src/claves.py     provision: la clave pública del alumno
src/entorno.py    provision: crear el silo y la red si no los tiene
src/imagenes.py   provision: imágenes de partida (y su descarga), qemu-img,
                  --base, tamaño y creación de discos
src/cloudinit.py  provision: user-data, meta-data y network-config
src/virsh.py      provision: llamadas a virsh y análisis de su salida
src/limpieza.py   provision: quién usa cada disco, qué se puede borrar,
                  conflictos con lo que ya existe y --limpiar (con confirmación)
src/espera.py     provision: espera a cloud-init por el agente, apagado,
                  reinicio en frío e instantánea de --examen-glusterfs
src/maquina.py    provision: orden de virt-install, plan, creación y resumen de
                  una máquina suelta
src/cluster.py    provision: base GlusterFS (--glusterfs y fase 1 del clúster)
                  y --gluster-cluster
src/gestion.py    provision: --listar, --eliminar y --eliminar-todo
src/pantallas.py  provision: las pantallas del asistente (prompt_toolkit), y las
                  de los tests (un guion de respuestas)
src/asistente.py  provision: el asistente (--menu): los pasos de cada caso
src/provision.py  provision: configuración, opciones, validaciones (también las
                  del entorno: libvirt, silo, red, IPs), flujo y marcha atrás
src/diagnosis_base.py      diagnosis: Resultado (OK, AVISO, ERROR, --), Informe,
                           formato de la salida y ejecutar_lectura() (órdenes
                           externas, con lista blanca)
src/diagnosis_textos.py    diagnosis: secciones del manual y lo que espera
src/diagnosis_claves.py    diagnosis: claves SSH (B5, B7, B10, D6)
src/diagnosis_archivos.py  diagnosis: user-data, meta-data y network-config
src/diagnosis_servidor.py  diagnosis: libvirt (solo lectura), silos, red,
                           imagen y disco, nombres libres y permisos
src/diagnosis_acceso.py    diagnosis: --acceso (estado, conectividad, ssh) y la
                           orden de virt-install de su registro
src/diagnosis_disco.py     diagnosis: el disco de una máquina apagada (guestfish)
src/diagnosis.py           diagnosis: opciones y flujo
src/acceso.py              acceso: por qué no puede entrar por ssh en su máquina
                           (estado, IP, puerto 22, ssh y, por el agente QEMU, su clave)
src/main.py       Despachador de subcomandos, --version y -h

tools/instalar.sh     Instala ssoo-us en un servidor (con sudo)
tools/comprobar_entorno.sh  Comprueba lo que necesitan los tests
requirements-dev.txt  Las dependencias de Python de los tests, con su versión
tools/datos_version_anterior.py  Genera tests/datos/vX.Y.Z/ con una versión
                      publicada (ver «Tests unitarios»)
```

Tras modificar cualquiera de ellos, regenera el programa:

```bash
python3 tools/build.py
```

`tools/build.py` concatena los fragmentos en el orden de su lista `ORDEN`: todos
comparten el espacio de nombres, así que no se importan entre sí, y las
importaciones de la biblioteca estándar van todas en `base.py` (el primero;
`main.py` va el último). Un test comprueba que `ssoo-us` está al día respecto a
los fuentes, y otro que todo fuente de `src/` está en `ORDEN`.

Solo biblioteca estándar, más lo que está en los servidores: PyYAML 5.4.1, el
módulo `libvirt` (`python3-libvirt`) y, solo para el asistente,
`prompt_toolkit` 3.0.28 (`python3-prompt-toolkit`, que se instala con `apt`; se
importa al abrir el asistente, no antes, y sin él `--menu` da el error 38). Para
desarrollar y probar, las versiones fijadas están en `requirements-dev.txt`. Los servidores tienen Python 3.10; el
código tiene que ser válido en 3.8 (un test lo comprueba con
`ast.parse(..., feature_version=(3, 8))`, pero no detecta funciones nuevas de la
biblioteca, como `str.removeprefix`: no las uses). La primera línea es
`#!/usr/bin/python3`, el del sistema, que es el que tiene esos módulos.

## Tests locales

### Tests unitarios (`unittest`)

Sobre el programa generado, que es lo que usará el alumnado, y con PyYAML y
`prompt_toolkit` (en macOS, PyYAML 5.4.1 no se compila con los Python
recientes; PyYAML 6 tiene la misma interfaz para lo que se usa):

```bash
python3.11 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests
```

Vale cualquier Python 3.8 o posterior en el que se instalen esas versiones (el
`.venv` de desarrollo usa 3.11; los servidores tienen 3.10).

`bash tools/comprobar_entorno.sh` comprueba, además, las herramientas externas que
usan los tests (`qemu-img`, `jq`, `ssh-keygen`, `script`, bash 4 o posterior y
los submódulos de bats) y dice cómo conseguir las que falten. `tools/aceptacion.sh`
lo lanza antes de empezar.

Sin PyYAML se omitirían los tests de `diagnosis` que revisan la estructura de
los archivos de cloud-init (unos 60), y sin `prompt_toolkit` los de las
pantallas del asistente. Para que no pase inadvertido, `test_dependencias.py`
falla si falta alguno. Para lanzar la suite sin ellos a sabiendas:
`SSOO_US_TESTS_SIN_DEPENDENCIAS=1`.

`test_version_anterior.py` comprueba que lo que creó la versión publicada
anterior sigue funcionando: la ficha de una máquina y su directorio
`cloudinit-*` (con IP fija), que se reconocen al eliminar y al buscar IP
ocupadas. Los ficheros están en `tests/datos/vX.Y.Z/silo/` y los genera
`tools/datos_version_anterior.py vX.Y.Z` con el `ssoo-us` de esa etiqueta.
Al publicar una versión, se generan los de la que pasa a ser la anterior y se
cambia `VERSION_ANTERIOR` en el test.

Los de `diagnosis` son `tests/test_diagnosis_*.py`, con `comun_diagnosis.py` y
`falso_libvirt.py` (una conexión de libvirt simulada que falla si se le pide
algo que no sea de lectura). Vienen de los de `ci-diagnosis` 1.1.0; además:

- `test_diagnosis_solo_lee.py`: `diagnosis` solo lee, aunque viva en un programa
  que escribe. Revisa los fuentes `src/diagnosis*.py` y `src/acceso.py` (no el
  programa entero, como hacía `ci-diagnosis`): ni llamadas de `os` que
  escriban, ni `open` para escribir, ni `shutil` o `tempfile`, ni `subprocess`
  fuera de `ejecutar_lectura()`, que solo admite las órdenes de su lista. Y no
  usan nada de `provision` (ni `ejecutar()`, ni `virsh()`, ni `fallar()`...):
  solo lo suyo, lo que `base.py` comparte a propósito (lista `COMPARTIDO`) y
  Python.
- `test_diagnosis_cruzado.py`: lo que genera `provision` (máquina suelta, con
  `--ssh-pass`, con `--extra-disks`, GlusterFS y nodo del clúster) no da ningún
  ERROR al revisarlo contra el manual (los archivos del silo: `user-data`,
  `meta-data`, `network-config`). Comprueba que los dos siguen las mismas
  convenciones (usuario, clave, interfaz, DNS, `routes:`). Cómo revisa
  `diagnosis` una máquina de `provision` (con los archivos de su
  `cloudinit-<máquina>/`) lo comprueba `test_diagnosis_provision.py`.

Los de `acceso` son `tests/test_acceso_maquina.py`: con libvirt y el agente QEMU
simulados, comprueban el diagnóstico y los pasos que da por grupos: la máquina,
la red, `ssh`, la clave de `administrador` y la orden que se aconseja.
`test_diagnosis_solo_lee.py` comprueba también que `acceso` solo lee.

De la documentación de usuario (README, `docs/` y `PROFESORADO.md`) se ocupan
dos tests. `test_ejemplos_documentacion.py` pasa cada orden de ejemplo de los
bloques de código por el analizador de opciones de su subcomando (con `XXX`,
`YYY` y `SU_USUARIO` sustituidos y sin las sinopsis) y compara el ejemplo de
salida de `diagnosis` con lo que imprime el programa. `test_tratamiento.py`
comprueba que se trata al alumno de usted.

Ningún test ni ejemplo puede llevar un UVUS real: el alumno de prueba es
`alu0000`.

### Tests de aceptación de `provision` (bats)

Son los 156 tests de bats de `ci-provision` 3.0.4, sin tocar lo que comprueban
salvo en las diferencias deliberadas (ver la lista de sustituciones):
`ssoo-us provision` tiene que pasar los mismos que `ci-provision.sh`. Salvo los del asistente: el de `ci-provision` usa `whiptail`
y el de `ssoo-us`, `prompt_toolkit`, así que sus 11 tests se quedan con `skip` y
los mismos casos están en `tests/aceptacion/asistente.bats` (más abajo).

Los tests de `ci-provision` lanzan el script siempre como `bash "$SCRIPT" ...`,
y `test/helpers.bash` fija `SCRIPT="$REPO_DIR/ci-provision.sh"`. Aquí `SCRIPT`
es un envoltorio, `tests/aceptacion/ssoo-us-provision`, que hace
`exec python3 ssoo-us provision "$@"`. Los mocks (`virsh`, `virt-install`,
`wget`, `curl`, `ping`, `whiptail`) se copian tal cual: `ssoo-us provision`
tiene que llamar a las mismas órdenes externas que `ci-provision.sh` para que
sirvan.

```
tests/aceptacion/
  ci-provision.bats    importado (no se edita)
  asistente.bats       los del asistente de ssoo-us (estos sí se editan)
  silo-red.bats        crear el silo y la red, y eliminar si libvirt o qemu-img
                       no contestan (de ssoo-us; se editan)
  espera.bats          si se apaga en la espera o no responde (de ssoo-us; se editan)
  examen.bats          --examen-glusterfs (de ssoo-us; se editan)
  marcha-atras.bats    la marcha atrás termina siempre y solo elimina lo suyo,
                       virsh tiene límite de tiempo y la salida cortada es una
                       interrupción (de ssoo-us; se editan)
  base-nueva.bats      con --limpiar, la imagen base GlusterFS nueva se construye
                       antes de eliminar lo anterior (de ssoo-us; se editan)
  simultaneas.bats     dos ejecuciones a la vez no se pisan (de ssoo-us; se editan)
  registro.bats        el registro de provision (de ssoo-us; se editan)
  helpers.bash         importado (no se edita)
  mocks/               importados (no se editan); descarga-comun es la parte
                       común de los de wget y curl
  mocks-ssoo-us/       virsh (silos, crear redes e instantáneas, fallos de cloud-init o del
                       agente en un solo dominio, cualquier orden que falle con
                       MOCK_FALLA o que no conteste con MOCK_CUELGA (solo con un
                       dominio, MOCK_FALLA_DE y MOCK_CUELGA_DE), un estado
                       guardado (MOCK_ESTADO_GUARDADO), domuuid, un dominio que aparece
                       a mitad con MOCK_APARECE_EN_DOMINFO; el resto, al de
                       mocks/), virt-install (el de mocks/, y con
                       MOCK_VIRT_INSTALL_ESCRIBE escribe en la salida) e ip;
                       y senal.bash, con el que virsh y virt-install mandan una
                       señal a provision (MOCK_SENAL) o la paran hasta que el
                       test la suelta (MOCK_ESPERA, MOCK_ESPERA_DE); para los
                       .bats de ssoo-us (se editan)
  ORIGEN               de qué commit de ci-provision salen
  fases.txt            en qué fase del port tiene que pasar cada test
  ssoo-us-provision    el envoltorio
  bats/                bats-core, bats-support y bats-assert (submódulos, en
                       los mismos commits que en ci-provision)
```

Se importan, no se copian a mano, con:

```bash
python3 tools/importar_aceptacion.py            # de ../ci-provision
python3 tools/importar_aceptacion.py RUTA       # de otra copia de ci-provision
```

El importador aplica una lista corta de sustituciones (`SUSTITUCIONES_HELPERS`
y `SUSTITUCIONES_BATS`), cada una con el número de apariciones que espera; si
los tests de `ci-provision` cambian y alguna no cuadra, no escribe nada y dice
cuál. Las sustituciones son:

- `SCRIPT` es el envoltorio; `REPO_DIR` es la raíz de este repositorio y los
  mocks están en `$MOCKS_DIR`.
- Las cargas de `bats-support` y `bats-assert` apuntan a `tests/aceptacion/bats`.
- El asistente (`--menu`) muestra la orden que lanza: `ci-provision.sh` escribe
  su `$0`; `ssoo-us provision` escribirá `ssoo-us provision`, que en los tests es
  `$ORDEN`.
- El test de la auditoría 5 y 6 anotaba los argumentos del proceso hijo del
  asistente con un `bash` falso en el `PATH`; `ssoo-us` lanza el hijo con su
  mismo intérprete de Python, así que los anota un `sitecustomize.py` (en
  `PYTHONPATH`).
- `--version` escribe `ssoo-us X.Y.Z` en vez de `ci-provision.sh X.Y.Z`.
- En seis tests, la orden termina con 72 y no con 0: los tres que agotan la
  espera y los tres en que cloud-init termina con errores (también «degraded
  done»). Es el error 72 de las diferencias deliberadas.
- Los textos de tú que comprueban algunos tests pasan a usted («no borre»,
  «Apague la máquina…», «su known_hosts», «No tiene máquinas»…): `ssoo-us`
  trata al alumno de usted y `ci-provision.sh` de tú.
- Trece tests se conservan con `skip` (para que la numeración y los nombres
  sigan siendo los de `ci-provision`; lista `OMITIDOS`): el que comprueba que
  `ci-provision.sh` está al día respecto a sus fuentes en bash, el que ejecuta
  `src/main.sh` y los 11 del asistente.

Para lanzarlos (hacen falta `qemu-img` y `jq`; en macOS:
`brew install qemu jq`; y los submódulos, con `git submodule update --init`):

```bash
bash tools/aceptacion.sh                         # todos
bash tools/aceptacion.sh --fase 2                # los de las fases 0, 1 y 2
bash tools/aceptacion.sh -f 'error 1[0-9]'       # los que coincidan con el filtro
bash tools/aceptacion.sh --tap > /tmp/a.tap      # en formato TAP, para contarlos
```

Usa el Python de `.venv` si existe y, si no, el `python3` del `PATH`
(`SSOO_US_PYTHON` lo cambia). El `bash` del `PATH` tiene que ser el 4 o posterior (en
macOS, el de Homebrew por delante de `/bin`). Tarda alrededor de un minuto.

`tests/aceptacion/fases.txt` reparte los 156 tests de `ci-provision.bats` y los
de los otros ocho ficheros entre las fases del port (una línea por test: la fase
y su nombre exacto); las fases son acumulativas y `--fase N` lanza los de las fases 0 a N. Un
test unitario comprueba que cada test está en una fase y solo en una: si se
reimportan o se añaden tests, hay que asignarles fase.

Hoy pasan todos: 143 de `ci-provision.bats` (y los 13 omitidos), los 13 de
`asistente.bats`, los 14 de `silo-red.bats`, los 15 de `espera.bats`, los 36 de
`examen.bats`, los 15 de `marcha-atras.bats`, los 18 de `base-nueva.bats`, los 10 de
`simultaneas.bats` y los 8 de `registro.bats`. Para comprobar el propio arnés se puede lanzar contra `ci-provision.sh` con un
envoltorio que quite la palabra `provision`
(`SSOO_US=envoltorio SSOO_US_PYTHON=$(command -v bash)`): entonces pasan todos
los de `ci-provision.bats` menos los seis que dependen de las sustituciones de
`$ORDEN` y de `--version`.

### Tests de aceptación del asistente (`asistente.bats`)

Los mismos casos que los 11 del asistente de `ci-provision.bats` (más los
suyos, como el de la clave pública), con el mismo
entorno y los mismos mocks, pero sin `whiptail`: el asistente toma las
respuestas de un guion y anota cada pantalla en un registro.

- `SSOO_US_ASISTENTE_GUION=FICHERO`: una línea por pantalla. La clave elegida
  (en el menú y en «elegir una»; vacía, la marcada), las claves marcadas
  separadas por espacios, el texto escrito, `si` para confirmar, o `<atrás>`
  o `<salir>`. Sin más líneas, `<salir>`.
- `SSOO_US_ASISTENTE_REGISTRO=FICHERO`: cada pantalla, en una línea
  (`TIPO: texto | opciones`, con `*` en la marcada).

Lo hace `PantallasGuion` (`src/pantallas.py`), que tiene las mismas operaciones
que las pantallas de verdad (`PantallasPT`). Esas, con `prompt_toolkit`, las
prueban los tests unitarios con una entrada de teclado simulada
(`TestPantallas`, en `tests/test_provision_asistente.py`), junto con el flujo de
cada caso (qué orden construye, que Atrás conserva lo escrito...).

Los tests de `ci-provision` leen variables de entorno con el prefijo
`CI_PROVISION_` (tiempos de espera, directorio compartido, clave pública, URI de
libvirt); `ssoo-us provision` las lee con los mismos nombres.

### Pruebas de equivalencia con `ci-provision.sh`

Los tests de bats solo miran trozos de la salida. `tools/equivalencia.py` lanza
las mismas órdenes con `ci-provision.sh` y con `ssoo-us provision`, cada una en
el entorno de los tests de aceptación (`preparar_entorno` de `helpers.bash`, con
los mocks) más una preparación propia del caso (que puede llamar a `programa`,
la implementación que se está probando, para los casos de varios pasos), y
compara el código, los ficheros que quedan en el `HOME` (con sus permisos), las
máquinas del libvirt simulado y el registro de llamadas a los mocks. Los textos
(la salida, los errores y el contenido de los ficheros) solo se comparan con
`--textos`: `ssoo-us` trata al alumno de usted y `ci-provision.sh` de tú, así que
no coinciden. Algunos casos mandan una señal a mitad (Ctrl+C, SIGTERM). Se
normalizan la orden (`$0`), la línea de la versión, la fecha del `instance-id`,
los segundos de «tras Ns» y el PID del fichero temporal de la descarga; en los
casos cuya espera se agota, el número de consultas al agente depende del reloj y
su registro no se compara. Los casos marcados con `conocida` son diferencias
deliberadas: se muestran (con «≈») pero no cuentan como fallo. Tarda unos 10
minutos:

```bash
python3 tools/equivalencia.py --fase 1        # la 3.0.4, sacada de ../ci-provision
python3 tools/equivalencia.py RUTA/ci-provision.sh
```

Compara siempre con `ci-provision` 3.0.4: sin ruta, la saca con `git` del commit
`REFERENCIA` de `../ci-provision` (el mismo del que se importaron los tests de
aceptación), aunque esa copia esté en otra versión; con una ruta, se niega si
el fichero no es la 3.0.4 (`tests/test_equivalencia.py`). El registro que
escribe `ssoo-us` en `~/.cache/ssoo-us` no cuenta como diferencia. Necesita un
bash 4 o posterior en el `PATH` (en macOS, el de Homebrew). Cada caso
lleva la fase a partir de la cual tiene que coincidir; al portar una fase se
añaden sus casos. El asistente (fase 6) no se compara: es distinto a propósito
(ver abajo).

### Diferencias deliberadas con `ci-provision`

La referencia es `ci-provision` 3.0.4: `ssoo-us provision` hace lo mismo, con
las mismas opciones, salvo lo que se enumera aquí. En la herramienta de
equivalencia, un caso con una diferencia deliberada lleva la opción `conocida`
con el motivo: se muestra con «≈» y no cuenta como fallo (`-h`, `--help`, los
casos que terminan con el error 72 y `--limpiar` con una base GlusterFS anterior,
que la construye aparte). Lo que `ssoo-us` hace de más se quita
antes de comparar (`sin_lo_propio`), solo con esos textos exactos: la ficha, la
lectura de más de la lista de redes, el `domstate` de la espera, las dos
opciones de más de cada `--disk`, el aviso de `--ssh-pass CONTRASEÑA`, el
`domblklist` del deshacer, las opciones de más de `undefine` y el «(espere a
que termine)» del aviso de la marcha atrás (cada uno, en su apartado). También
se quitan el bloqueo del silo (`.ssoo-us.lock`, el del error 24) y las
lecturas que hace de más (`LECTURAS_DE_MAS`): el `dominfo` antes de
`virt-install` y el `domuuid` después (otra orden pudo crear la misma máquina a
la vez), el `dominfo` de la marcha atrás y el `virsh list --all --name` y los
`domblklist --inactive` de la comprobación de la imagen cloud usada. Estas solo
se quitan si, sin ellas, quedan las mismas llamadas que hace `ci-provision` y en
el mismo orden (`sin_lecturas_de_mas`).

#### El asistente

- **El asistente (`--menu`) usa `prompt_toolkit`, no `whiptail`**: botones
  «Atrás» y «Siguiente» (Atrás vuelve al paso anterior
  con lo que ya se había escrito; desde el primero, al menú), ratón y `Esc`
  para volver. Hace los mismos casos y lanza las mismas órdenes; los textos de
  sus pantallas no son los mismos. Ctrl+C en una pantalla sale del asistente;
  en lo que lanza, lo interrumpe y lo deshace (mientras trabaja el proceso hijo,
  el padre atiende SIGINT con un manejador que no hace nada; no lo ignora,
  porque el hijo heredaría la señal ignorada y ya no podría atraparla).
  Antes de las pantallas de crear algo comprueba el silo, la red y la clave
  pública (las comprobaciones de los errores 30, 40 y 31), y ofrece crear lo
  que falte: si falta o no vale, lo avisa y vuelve al menú, en vez de dejar que
  el alumno lo rellene todo y que la orden falle al final (en `ci-provision`,
  `--menu` se salta la de la clave). Ver y eliminar no los necesitan; `--menu`
  sin silo abre el asistente en lugar de dar el error 30.

#### Lo que se ofrece crear, la ficha, la imagen y los discos

Hay alumnos que usan la herramienta sin haber visto qué es una clave, un silo o
una red virtual: por eso `provision` ofrece crear lo que falta en lugar de
terminar con un error. Ninguno de estos añadidos cambia lo que comprueban los
tests heredados.

- **Crear la clave SSH.** Si el alumno no tiene ninguna (ni `~/.ssh/id_rsa` ni
  `~/.ssh/id_rsa.pub`, con la ruta por defecto), se le ofrece crearla con
  `ssh-keygen -t rsa -N ""` (sin contraseña: quien no sabe de claves no sabría
  qué hacer cuando `ssh` se la pidiera): una pregunta `[s/N]` desde una
  terminal, sin preguntar con `--si`, y una pantalla en el asistente. Sin
  terminal o con `--dry-run`, el error 31 de siempre (`claves.py`). Si existe la
  privada sin la pública, nunca se genera otra (perdería el acceso a sus
  máquinas): el error 31 le da `ssh-keygen -y -f ~/.ssh/id_rsa > ~/.ssh/id_rsa.pub`.
- **Crear el silo y la red** (`entorno.py`). Si no tiene silo o red, se le
  ofrece crearlos, cada uno con su pregunta, como en las secciones 5.2 y 5.3 del
  manual: el directorio `~/imagenesMV` y el silo de libvirt
  `USUARIO-imagenesMV` (`pool-define-as … dir --target`, `pool-start`,
  `pool-autostart`); la red `USUARIO-red`, NAT, `192.168.X.0/24`, DHCP de la
  `.128` a la `.254`, sin IPv6 (`net-define`, `net-start`, `net-autostart`). `X`
  no puede salir del DNI, como en el manual: es la primera `/24` que no se solapa
  con ninguna red de libvirt del servidor (de cualquier usuario, también las
  paradas: `net-list --all`) ni con sus rutas (`ip -4 route show table all`,
  también las `blackhole`, `unreachable`...). Igual que la clave: `[s/N]` desde
  una terminal (entrada y salida), sin preguntar con `--si`, una pantalla en el
  asistente; sin terminal o con `--dry-run`, los errores 30 y 40 de siempre. El
  orden es el mismo en la línea de órdenes y en el asistente: silo, clave, red.
  Ver y eliminar máquinas no ofrecen nada (error 30; en el asistente, una
  pantalla que dice que no hay silo).
  - Silo: si no se puede crear el directorio, error 30 con el motivo. Si ya
    hay un silo de libvirt (de cualquier nombre) que apunta a `~/imagenesMV`, se
    usa ese; si el suyo apunta a otro sitio, no se toca. Si libvirt no deja
    registrarlo o arrancarlo, se avisa (con la orden que falta) y se sigue: a
    provision le basta el directorio.
  - Red: antes de preguntar se dice que se está buscando (son un `net-dumpxml`
    por cada red del servidor). Si no queda ninguna libre, error 40 que lo dice.
    Si no arranca (otro alumno ha cogido la misma a la vez, o algo que la
    búsqueda no ve la usa), se deshace (`net-undefine`) y se prueba con la
    siguiente libre, hasta `INTENTOS_RED` (5) veces; si ninguna arranca, error
    40 con las que se han probado. Con `--red` no se ofrece crear ninguna.
  - Tests: `test_provision_silo_red.py` y `tests/aceptacion/silo-red.bats`, con
    un `virsh` propio (`tests/aceptacion/mocks-ssoo-us/virsh`, que añade
    `pool-*` y la creación de redes y pasa el resto al de `ci-provision`) y un
    `ip` simulado.

- **La ficha** (`--no-ficha` para no crearla). El resumen final se guarda en el
  silo, en `MAQUINA-ficha.txt` (con `--prefijo`, `PREFIJO-MAQUINA-ficha.txt`; en
  el clúster, una por nodo con el resumen entero), con modo 600 porque lleva
  contraseñas, y con la fecha y la orden (sin la contraseña de `--ssh-pass`). La
  primera línea lleva la marca `(la escribe ssoo-us provision)`: solo se
  sobrescribe o se borra un fichero con esa marca, nunca uno del alumno que se
  llame igual ni un enlace. `--eliminar` la borra con la máquina (aunque ya no
  exista la máquina); `--eliminar-todo`, las de sus dominios; con `--no-ficha`
  se quita la que hubiera quedado de una máquina anterior con ese nombre. La
  base GlusterFS suelta (`--glusterfs`) no tiene ficha: no es una máquina.

- **La imagen cloud descargada, en 0644**, sea cual sea la umask del alumno.
  Con la máquina encendida libvirt le pone el grupo `kvm`, el de todos los
  alumnos; con la umask 002 de las cuentas con grupo propio quedaría en 0664 y
  cualquiera podría escribir en la imagen de la que dependen sus máquinas
  (`diagnosis` lo avisa). `descargar_imagen_base` la deja en 0644, tanto
  descargada como copiada del directorio compartido. Lo
  mismo con el disco copiado de `ubuntu-base` (`crear_disco_copia`): `cp`
  conserva el modo del original, que en los servidores es 664. Los discos que
  crea `qemu-img` (copias COW, discos extra) no lo necesitan: `qemu-img` los
  crea siempre con 0644, sea cual sea la umask.

- **La imagen cloud del silo, sin usar (error 36).** Si el alumno ha arrancado
  una máquina directamente sobre la imagen descargada, esta lleva dentro un
  sistema ya configurado: cloud-init no llega a terminar en lo que se construye
  sobre ella, y la espera se agota (en la base GlusterFS, el error 70) una y otra
  vez. `comprobar_imagen_sin_usar` (en `imagenes.py`) mira la imagen que ya
  estaba en el silo (no la recién descargada) y se detiene antes de crear nada,
  también con `--dry-run`, si:
  - es el disco de una máquina del alumno (`maquina_con_la_imagen`: las que
    empiezan por su usuario o su `--prefijo`, también las que esta orden va a
    rehacer con `--limpiar`, que no eliminaría la imagen). Mirar las de todo el
    servidor costaría una orden de `virsh` por máquina; una encendida de otro
    nombre que la tenga abierta la detecta el bloqueo de `qemu-img info` sin `-U`;
  - tiene instantáneas o depende de otra imagen;
  - (solo en noble) mide más del doble que la publicada (`TAM_IMAGEN_BASE`, 3,5
    GiB): la han agrandado para usarla como disco. No se exige el tamaño exacto
    porque la que se descarga puede cambiar de una compilación a otra, y entonces
    todas las del silo se tomarían por usadas sin que la descarga lo arreglara.

  No toca la imagen: el mensaje da el `mv` para apartarla con el sufijo
  `-usada.img` (que `--eliminar-todo` no considera, porque no es un `.qcow2`),
  salvo si es el disco de una máquina, que dejaría de arrancar. Lo comprueban
  `tests/test_provision_imagen_usada.py` y un test de `silo-red.bats`; en
  `ci-provision` no hay nada equivalente, así que `tools/equivalencia.py` quita
  al comparar el `virsh list --all --name` y el `domblklist --inactive` de cada
  máquina del alumno.

- **La base GlusterFS se construye antes de eliminar lo anterior.** Con
  `--limpiar` y una base que construir (`base_que_se_construye`: `--glusterfs`, o
  `--gluster-cluster` sin `--base`), `comprobar_conflictos` elimina en el momento
  solo lo que estorba para construirla (`lo_que_estorba`: el dominio de la base y el
  disco provisional, restos de una construcción anterior) y deja el resto en
  `o.eliminar_con_la_base`. El disco con el nombre definitivo se elimina también al
  empezar si es el de una base a medias y no depende nada de él: sin su dominio,
  parecería buena. Para saberlo, `crear_base_gluster` deja en la carpeta cloud-init
  el fichero `base-en-construccion` con el UUID del dominio, y lo borra cuando la
  base está lista; si sigue definido un dominio con ese UUID, no llegó a estarlo
  (`es_base_a_medias`). El disco de una máquina normal con ese nombre, o de una base
  hecha a mano, se aplaza como los demás. Lo aplazado puede
  acabar conservándose, así que `lo_que_estorba` lo cuenta como lo que se
  conserva: si algo es copia del disco provisional, o no se puede leer, error 21.
  `crear_base_gluster`, si la base anterior está entre lo aplazado (aunque ya no
  exista el fichero) o existe, construye en `disco_provisional(disco)` (`gluster-base.nueva.qcow2`);
  si no, directamente con su nombre. Con la base apagada y sin dominio, la saca
  de la marcha atrás (`o.base_conservada`), vuelve a comprobar lo aplazado con los
  datos de ese momento (`comprobar_aplazado`: lo que ya no existe sale de la lista;
  si algo ya no se puede eliminar, error 21 sin eliminar nada), lo elimina
  (`eliminar_elementos`) y, si hacía falta, la renombra. Si falla antes, la
  marcha atrás borra solo el provisional y lo anterior sigue intacto; si falla
  después, la base se conserva.
  La carpeta cloud-init de la base se rehace siempre (`preparar_workdir`): su
  dominio ya no existe. A la base se la espera `WAIT_TIMEOUT_BASE` (900 s; la
  variable `CI_PROVISION_WAIT_TIMEOUT`, si se da, manda en las dos esperas).
  `eliminar_elementos` anota cada elemento en cuanto lo ha eliminado
  (`o.eliminados_antes`) y lo quita de lo pendiente; el rótulo final de la
  marcha atrás enumera lo eliminado y, si queda algo pendiente, dice que sigue
  como estaba, en todos los modos; mientras no se ha eliminado nada de lo aplazado
  (`o.aplazado_eliminado`), dice que solo han sido los restos de la base. El
  nombre provisional no se propone para `--base`. Lo comprueban
  `base-nueva.bats`, `examen.bats`, `marcha-atras.bats` y, para el asistente,
  `test_provision_asistente.py`.
- **Carga del servidor** (`carga_alta` en `espera.py`): la carga media de 5
  minutos (`/proc/loadavg`) entre los núcleos, por encima de 1,0, o la presión
  de disco (`/proc/pressure/io`, `some avg60`), por encima del 30 %. Con
  `--gluster-cluster` y `--examen-glusterfs` (salvo con `--dry-run`) se avisa
  antes de la confirmación (`avisar_carga`) y el
  error 70 da las cifras (`consejo_carga`). Al agotarse una espera se vuelve a
  mirar (`nota_carga`: el aviso de `esperar_maquinas` y el error 72 de las que no
  terminan a tiempo), porque el disco puede saturarse después de empezar. Solo
  avisa, nunca impide seguir. Si
  no se puede leer, no dice nada (en el Mac no hay `/proc`). Los umbrales están
  sin calibrar con datos de los servidores. Lo comprueba
  `tests/test_provision_carga.py`.
- **Sin actualizaciones automáticas** (`cloudinit.py`). En todos los modos, el
  user-data escribe `FICHERO_SIN_ACTUALIZACIONES`
  (`/etc/apt/apt.conf.d/99ssoo-us-sin-actualizaciones`, con
  `APT::Periodic::Enable`, `Update-Package-Lists` y `Unattended-Upgrade` a
  "0") en `write_files`, y la primera orden de `runcmd` desactiva
  `apt-daily.timer` y `apt-daily-upgrade.timer`. En el primer arranque el
  fichero llega antes que cualquier `apt-daily`: lo escribe
  `cloud-init.service`, que va antes de `sysinit.target`, y
  `cloud-final.service` va antes de `apt-daily.service`. Al actualizarse, los
  paquetes reinician sus servicios por su cuenta (en los nodos, `glusterd`), y
  muchas máquinas actualizándose a la vez cargan el disco del servidor. El fichero se llama `99…` para leerse
  después de `20auto-upgrades` y es propio, así que sigue ahí aunque se purgue
  el paquete. No se desinstala `unattended-upgrades` ni se toca su servicio:
  basta con lo anterior. Los nodos lo llevan también, por si salen de una base
  construida sin él. Lo comprueba `tests/test_provision_actualizaciones.py`.
- **`glusterd` sin límite de reinicios** (`cloudinit.py`). En la base GlusterFS
  y en los nodos, el user-data escribe además `DROPIN_GLUSTERD`
  (`/etc/systemd/system/glusterd.service.d/ssoo-us-sin-limite.conf`, con
  `StartLimitIntervalSec=0` en `[Unit]`): un `apt upgrade` hecho a mano
  reinicia `glusterd` (con `needrestart`) en cada tanda que toca una de sus
  bibliotecas, y con el límite de la unidad de Ubuntu (seis arranques por
  hora) se quedaría parado. Si `glusterd` falla de verdad, la unidad lo
  reintenta cada `RestartSec` (60 s). La segunda orden de `runcmd`,
  `systemctl daemon-reload`, hace que systemd lo lea en el primer arranque:
  si no, solo lo leería al instalar un paquete que lo recargue o al reiniciar,
  y con `--no-wait` no hay reinicio final ni, en los nodos, instalación. Las
  máquinas normales no lo llevan.
- **Topes del servidor compartido.** `validar_valores` admite `--ram` de 512 a
  4096 MB y `--vcpus` de 1 a 4 (`RAM_MB_MAXIMO`, `VCPUS_MAXIMO`; el material usa
  como mucho 2048 y 2), con el error 13. `comprobar_espacio_libre`, en
  `validar_entorno` justo antes de la imagen base, da el error 32 si al sistema
  de ficheros del silo le quedan menos de 2 GiB (`ESPACIO_LIBRE_MINIMO`), también
  con `--dry-run`; si no se puede medir, sigue. Va antes de lo que elimina
  `--limpiar`, así que con el disco casi lleno hay que eliminar antes la máquina
  que se va a rehacer (el mensaje lo dice). Mide el sistema de ficheros
  (`shutil.disk_usage`), no la cuota de cada usuario: si el servidor la tuviera,
  no la vería. Lo libre se da redondeado hacia abajo (`espacio_legible`). Con
  `--glusterfs --imagen ubuntu-base` el disco es una copia completa, que puede
  pasar de 2 GiB. No se limita el número de máquinas (el clúster ya son cinco)
  ni `--tam` (los qcow2 crecen con el uso). Lo comprueba
  `tests/test_provision_recursos.py`; los tests de aceptación y
  `tools/equivalencia.py` miden el disco real del ordenador que los lanza.

- **Discos con `discard=unmap,detect_zeroes=unmap`.** Cada `--disk` de
  `virt-install` lleva las dos opciones (`construir_comando`, en `maquina.py`).
  Sin `detect_zeroes`, QEMU guarda en el qcow2 como datos los bloques de ceros
  que escribe la máquina, y las órdenes del boletín 2 que recorren un disco entero
  (`dd` de una unidad, `pvmove`, la sincronización y la reconstrucción del RAID)
  dejan los discos extra casi llenos en el servidor. Con `unmap`, además, se
  devuelve el espacio de lo que el invitado descarta (`fstrim`, `lvremove`).
  Solo cambia la definición de los discos de las máquinas nuevas: las órdenes y
  las opciones de `ssoo-us` son las mismas, y lo único que cambia de la salida
  es la orden de `virt-install` que se muestra. En la herramienta de equivalencia,
  `sin_lo_propio` quita las dos opciones antes de comparar. Lo comprueban
  `test_provision_entorno.py` (la orden) y `examen.bats` (los ocho discos de
  cada nodo).

#### La espera y el código de salida

- **Si la máquina se apaga o se elimina durante la espera, se deja de esperarla**
  (`se_ha_parado`, `o.paradas`). `ci-provision` sigue hasta agotar `WAIT_TIMEOUT`
  y dice «Puede que siga(n) instalando paquetes». Vale para las dos esperas: a
  cloud-init (`esperar_maquinas`) y a que responda tras el arranque final
  (`reiniciar_en_frio`, que solo da por reiniciadas las que responden).
  - Solo se pregunta por `virsh domstate` cuando el agente no da la IP. Cuentan
    `shut off` y `crashed`. Si `domstate` falla, solo se da por eliminada si
    libvirt contesta con la lista de máquinas y ella no está: un fallo puntual no
    basta.
  - En el clúster se sigue con los demás nodos. A las apagadas no se les da el
    aviso de `on_reboot` (al arrancarlas ya usan la definición definitiva), sino el
    de repetir con `--limpiar`: el medio de cloud-init ya no está en la definición
    persistente y arrancarlas puede no completar la configuración (una máquina
    apagada con `virsh destroy` en mitad de cloud-init puede no llegar a
    terminarlo al arrancarla). En el clúster se avisa de que `--limpiar` rehace
    todos los nodos.
  - El resumen y la ficha lo dicen («Estado» o «OJO»); de una eliminada no hay
    ninguno de los dos.
  - La base GlusterFS da el error 70 y se deshace, como cuando se agota el tiempo.
    La máquina suelta y el clúster terminan con el error 72 (abajo).
  - Tests en `tests/aceptacion/espera.bats`.

- **La máquina que no responde tras el reinicio en frío se arranca otra vez.**
  `ci-provision` solo avisa. Aquí, si el agente no da ninguna IP en `WAIT_TIMEOUT`,
  `volver_a_arrancar` (`espera.py`) la apaga con `virsh destroy`, la arranca y
  `esperar_respuesta` la espera otra vez, con el mismo límite. Una sola vez, y no
  a la que responde con otra IP (no está colgada), a la que se ha apagado ni a
  la que otra orden ha sustituido. Si no arranca, queda en `o.paradas` como apagada,
  con el error de `virsh`, y el resumen lo dice. Si `virsh` no contesta con esa
  máquina, cuenta como que no responde y las demás siguen (en el examen, con su
  instantánea). Antes de apagarla deja en el registro su
  estado y el tiempo de procesador que ha usado (`virsh domstats`), para saber si
  estaba parada o trabajando. No se hace en la espera de cloud-init: ahí
  quedaría a medio configurar. Tests en `espera.bats` y `examen.bats` (con
  `MOCK_NO_RESPONDE_HASTA` y `MOCK_START_FALLA_DESDE`) y en `TestEjecucionesSimultaneas`
  (`test_provision_crear.py`).

- **Error 72: creada, pero sin confirmar la configuración.** `ci-provision`
  termina con 0 aunque una máquina se apague o desaparezca durante la espera,
  cloud-init termine con errores, la espera se agote o, en el examen, algún nodo
  se quede sin la instantánea: solo lo avisa en pantalla. Aquí termina con 72, al
  final y con el resumen y la ficha ya hechos (de las que siguen existiendo), para
  que quien lance la orden desde un script lo sepa. `esperar_configuradas` anota
  en `o.esperadas` las máquinas o los nodos que se entregan (no la imagen base,
  que ya falla con 70 o 71);
  `ejecutar_provision` llama al final a `fallar_si_incompletas`, que pregunta a
  `por_que_incompleta` por cada una. Siguen con 0 `--no-wait`, la máquina que se da
  por terminada sin poder consultar cloud-init («asumido») y el reinicio en frío
  que no se completa (la configuración ya había terminado), salvo en el examen,
  donde el nodo se queda sin instantánea: solo cuenta lo que pasa durante la
  espera (`paradas_en_espera`, `sustituidas_en_espera`), y `maquina_lista` vuelve a
  comprobar si otra orden la ha sustituido después de consultar cloud-init. El
  motivo de un nodo del examen es el de su nota en el resumen (`nota_nodo`). Seis
  tests importados de `ci-provision.bats` esperan 0 al agotarse la espera o con
  cloud-init terminado con errores: el importador los cambia a 72
  (`SUSTITUCIONES_BATS`). Lo comprueban `espera.bats`, `examen.bats`,
  `simultaneas.bats` (la sustituida) y `TestSiNoConstaQueHayanQuedadoBien`
  (`test_provision_crear.py`).

#### La infraestructura de los controles

- **`--examen-glusterfs`** (`aplicar_examen`): la infraestructura de los controles de
  GlusterFS con una orden. Activa `--limpiar --gluster-cluster --discos-nodo 7` y usa
  el código del clúster, con tres diferencias: los mensajes que no valdrían (los que
  sugieren `--limpiar`, `--base` u otro nombre de máquina, y el aviso de lo que se
  pierde al eliminar), la entrega, apagados y con instantánea, y Podman en
  `server4` (abajo).
  - **Siete discos en todos los nodos**, para que la orden larga dé lo mismo. Un disco
    vacío ocupa unos 200 KB.
  - **No admite lo que cambia el estado de partida** (`--base`, `--imagen`, `--tam`,
    `--ssh-pass`, `--no-wait`...): con `ubuntu-base`, `sudo` pide contraseña; con
    `--no-wait`, los nodos se apagan en su primer reinicio. Error 10, el de siempre
    para las opciones incompatibles.
  - **Lo que sugieren los errores tiene en cuenta que elimina sin escribir
    `--limpiar`**: la orden con `--ip-inicial` lleva el `--prefijo` y la `--red`, y si
    algo responde en la IP de un nodo (suelen ser los del boletín hechos a mano y
    encendidos) se dice cómo eliminarlo en lugar de proponer otras IP. Nunca se
    aconseja `rm`: `--listar` enseña como sueltos los discos de otro prefijo.
  - **Entrega los nodos apagados, con la instantánea `estado_inicial`**
    (`apagar_con_instantanea` en `espera.py`): tras el reinicio en frío, los que han
    vuelto a responder se apagan y se toma de cada uno una instantánea interna con la
    máquina apagada (`--atomic`; guarda los discos qcow2 y la definición
    persistente). Si la definición persistente aún tiene la ISO de cloud-init, se
    intenta expulsar otra vez y, si sigue, no se toma (al revertirla fallaría: S1 de
    la FAQ). Un nodo que no se apaga o se queda sin instantánea es un AVISO, no un
    error: el resumen dice en su nota por qué y si está encendido o apagado
    (`anotar_sin_instantanea` mira `domstate`), la orden de revertir solo lleva los
    que la tienen y, si falta en alguno, propone repetir la orden. La orden larga
    sigue igual (encendidos, sin instantánea).
  - No está en el asistente, donde se llega a la misma infraestructura con «Eliminar
    antes…» y «7 discos por nodo» (sin el apagado, la instantánea ni Podman).
  - Tests en `tests/aceptacion/examen.bats`, `test_provision_opciones.py` y
    `test_provision_podman.py`. En
    `equivalencia.py` no hay casos: `ci-provision` no tiene esta opción.
  - **Podman en `server4`** (solo con esta opción y solo en ese nodo; la orden
    larga y el boletín, igual). Va en el cloud-init del nodo
    (`yaml_paquetes_y_ficheros`, `NODO_PODMAN`): `package_update: true` y el paquete,
    en lugar del `package_update: false` de los demás nodos. No va en la base para que
    los otros tres sigan como los del boletín. Si apt falla, cloud-init informa de
    errores (el aviso de siempre) y el nodo sigue su camino (reinicio en frío e
    instantánea). A `server4` no se le da por terminado si no se puede consultar
    cloud-init (`exigir_estado_ci_de`, como a la base): el reinicio en frío podría
    cortar apt a medias; si no consta, se agota la espera y queda encendido y sin
    instantánea. El resumen solo dice «instalado» si consta que cloud-init terminó
    bien en él, y no dice nada de Podman si `server4` se ha eliminado
    (`linea_podman`). Con la orden larga, el único cambio en los ficheros cloud-init
    son esas líneas (lo comprueba `examen.bats`). `MOCK_CI_RESULT_DE` y
    `MOCK_EXEC_UNSUPPORTED_DE` (simulado de `mocks-ssoo-us`) hacen fallar cloud-init,
    o su consulta, en un solo dominio.

#### Eliminar, deshacer y las interrupciones

- **Si no se puede comprobar qué discos están en uso, no se elimina nada.** Lo
  que decide qué se puede borrar (`--eliminar`, `--eliminar-todo`, `--limpiar`)
  y el `--base` que no puede ser el disco de una máquina se basan en
  `virsh list --all`, `virsh domblklist` y `qemu-img info`. En `ci-provision`, un
  fallo de esas órdenes cuenta como respuesta vacía (`|| true`). Aquí:
  - si falla `virsh list --all` (`dominios_del_servidor`), error 38;
  - si falla el `domblklist` de una máquina (`discos_persistentes`), se vuelve a
    pedir la lista: si la máquina ya no está (otro usuario la ha eliminado
    mientras tanto), no tiene discos; si sigue, error 38;
  - si no se puede leer la imagen base de un fichero del silo que se conserva
    (`leer_respaldo` devuelve `None`), `filtrar_borrables` termina con el error
    22 (21 al crear, en `comprobar_conflictos`, `lo_que_estorba` y `comprobar_aplazado`) antes de eliminar nada, y dice
    qué fichero es: cualquiera de los que se iban a eliminar podría ser su
    imagen base. De los que se eliminan no hace falta saberlo. (Si `qemu-img
    info` no contesta a tiempo, es el error 38: ver más abajo.)

  El error 22 de `--eliminar-todo` enumera, además, lo que se conserva y por qué,
  como el de `--eliminar`. Con un `virsh` que funciona, las llamadas son las
  mismas y en el mismo orden. Lo comprueban `test_provision_gestion.py`
  (`TestSiLibvirtOQemuImgFallan`) y dos tests de `silo-red.bats` (con
  `MOCK_FALLA=domblklist` y con un disco en 0000).

- **Los discos que `--limpiar` deja sueltos se dicen** (`avisar_discos_sueltos`,
  en `limpieza.py`): los del silo conectados a las máquinas que se eliminan y que
  no están entre los que se van a crear. No se eliminan, porque `--limpiar`
  promete eliminar solo lo que estorba. La orden `rm` lleva los que admite
  `filtrar_borrables` y la da `eliminar_elementos`, cuando las máquinas ya no
  existen: antes podría copiarla quien cancela, usa `--dry-run` o se queda sin la
  base nueva, y borraría discos en uso. La imagen de partida (`--base`) no cuenta
  como suelta. Es un aviso: si algo no se puede comprobar, la orden sigue. Lo
  comprueban `test_provision_gestion.py` y un test de `silo-red.bats`.

- **Eliminar una máquina con estado guardado.** `ci-provision` elimina las
  máquinas con `virsh undefine --snapshots-metadata`, que libvirt rechaza si la
  máquina tiene estado guardado (`virsh managedsave`, el «Guardar» de
  virt-manager), puntos de control o NVRAM. Aquí, todos los `undefine` y las
  órdenes que se aconseja escribir a mano llevan `OPCIONES_UNDEFINE` (`virsh.py`):
  `--snapshots-metadata --managed-save --checkpoints-metadata --nvram`
  (`orden_undefine`); libvirt 8.0 las admite todas y, sin estado guardado ni
  NVRAM, no fallan. Además, si una máquina no se puede eliminar, `--eliminar` y
  `--eliminar-todo` siguen con las demás (`ejecutar_eliminacion` anota las que
  fallan en `plan.fallidas`) y conservan lo suyo, que el plan anota en
  `de_maquina` (sus discos, su carpeta cloud-init y su ficha), y toda la cadena de
  imágenes base de sus discos (`lo_que_se_conserva`): `filtrar_borrables` había
  decidido qué se borraba contando con que la máquina desaparecía, así que sin
  esto se borraría, por ejemplo, la imagen base del clúster. Vale también para los
  discos sin máquina de `--eliminar-todo`. Al final, `fallar_si_no_se_eliminaron`
  da el error 22: el motivo (la última línea del error de libvirt), que la máquina
  ha quedado apagada, lo que se conserva, la orden que hay que repetir (en
  `--eliminar`, los nombres que aún tienen algo) y, si vuelve a fallar, el
  `undefine` a mano y el `rm` de los discos que no llevan su nombre
  (`sin_su_nombre`), que la orden no encontraría. `--limpiar` y el examen se paran
  en el primer fallo (error 21): no deben crear nada si no han podido eliminar
  algo. `tools/equivalencia.py` quita al comparar `--managed-save`,
  `--checkpoints-metadata` y `--nvram`. Lo comprueban `silo-red.bats`
  (`MOCK_ESTADO_GUARDADO` y `MOCK_FALLA_DE`), `marcha-atras.bats`, `examen.bats` y
  `TestSiUnaMaquinaNoSePuedeEliminar` (`test_provision_gestion.py`).

- **La marcha atrás termina siempre.** En `ci-provision`, el `trap` de INT, TERM
  y HUP sigue activo mientras deshace, y un fallo al escribir en una terminal
  cerrada la corta. Aquí, en cuanto se empieza a salir con error:
  - se ignoran SIGINT, SIGTERM y SIGHUP (`ignorar_senales`), también en los
    `virsh` que se lanzan desde ahí, que heredan la señal ignorada;
  - los avisos se escriben con `avisar()`, que no falla si la terminal ya no
    está, y al final se descarta lo que quede por escribir (`soltar_terminal`),
    para que el código de salida sea el de provision (130, o 141 con la salida
    cortada) y no el de Python;
  - el aviso dice «Deshaciendo lo que se había creado en esta ejecución (espere
    a que termine):» (`tools/equivalencia.py` quita el paréntesis al comparar).
- **`virsh` y `qemu-img info` tienen límite de tiempo:** 60 s (300 s para
  `snapshot-create-as`; en los tests, `CI_PROVISION_VIRSH_TIMEOUT`). Si se agota,
  `ejecutar` lanza `TiempoAgotado`; `virsh` lo convierte en `LibvirtNoContesta`
  (error 38, «libvirt no ha contestado en 60 s a «virsh ORDEN»») y
  `qemu_img_info`, en el error 38 con la imagen. Si la creación ya estaba
  completa (pasa sobre todo durante la espera), las máquinas se conservan y, si
  a alguna no se le ha quitado el medio de cloud-init (`o.expulsados`), se avisa
  como con Ctrl+C. En la marcha atrás, en cambio, no se para: deja de llamar a
  `virsh`, conserva los discos y los ficheros de cloud-init de los dominios que
  pueden seguir definidos y da la orden `--eliminar` (ver abajo). Las órdenes
  que escriben en la terminal (`virt-install`, `cp`, `qemu-img convert`,
  `wget`) no tienen límite: pueden tardar mucho sin que nada vaya mal, y se
  pueden cortar con Ctrl+C.

Lo comprueban `test_provision_crear.py` (`TestMarchaAtrasSinInterrupciones`),
`test_provision_gestion.py` (`TestLimiteDeTiempo`) y `marcha-atras.bats` (un
segundo Ctrl+C, la terminal que se cierra y `virsh` que no contesta al listar,
durante la espera y al deshacer, con `MOCK_SENAL` y `MOCK_CUELGA`).

- **La marcha atrás solo elimina sus dominios.** Los nombres de dominio son de
  todo el servidor: dos alumnos con el mismo `--prefijo` pueden crear a la vez
  uno igual, y el `virt-install` que llega tarde falla por el nombre. En
  `ci-provision`, el deshacer lo elimina igual. Aquí, antes de eliminar un
  dominio anotado, `de_esta_ejecucion` mira con `domblklist --inactive` si
  alguno de sus discos es de los creados en esta ejecución; si no, no se toca.
  Si no se puede saber, si `undefine` falla o si libvirt deja de contestar, el
  dominio puede seguir definido: se conservan sus discos y su carpeta cloud-init
  (los que `crear_maquina` anota en `o.ficheros_de`; si de alguno no se sabe,
  todo lo creado en la ejecución) y se da la orden `--eliminar` con esas
  máquinas. Lo demás se borra como siempre. Con libvirt contestando, el
  deshacer hace una llamada más por dominio (`domblklist`), que
  `tools/equivalencia.py` quita al comparar (`DISCOS_EN_EL_DESHACER`). Lo comprueban
  `simultaneas.bats` (`MOCK_APARECE_EN_DOMINFO` en el deshacer),
  `marcha-atras.bats` (`MOCK_FALLA=domblklist` y `undefine`, `MOCK_CUELGA`,
  `MOCK_CUELGA_DE` con un nodo del clúster y `MOCK_ISO_PERSISTENTE`) y
  `TestMarchaAtrasSinInterrupciones`.

- **La salida cortada es una interrupción.** Si se cierra la orden que recibe la
  salida (un `| head` que ya ha terminado, un `| tee` cortado), en
  `ci-provision` el script muere a la primera escritura sin deshacer nada.
  Aquí, tanto si falla una escritura de provision (`BrokenPipeError`) como si
  muere por SIGPIPE una orden que escribe en ella (`virt-install`, código -13),
  `salida_cerrada` lo trata como Ctrl+C: deshace lo creado (o, con la creación
  completa, la conserva y avisa del medio si falta quitarlo), avisa con
  «Interrumpido: se ha cerrado la orden que recibía la salida del script (un
  head, un tee…).» y termina con el 141. Si no se había creado nada
  (`--listar`, `--dry-run`), sale con el 141 sin más. Lo comprueba
  `marcha-atras.bats`, con `MOCK_VIRT_INSTALL_ESCRIBE`.

- **Una sola ejecución a la vez por silo.** En `ci-provision`, dos ejecuciones
  del mismo alumno a la vez pueden eliminarse lo creado la una a la otra (con
  `--limpiar`, o en la marcha atrás). Aquí, lo que crea o elimina (todo menos
  `--listar`, `--dry-run` y el asistente, cuyas órdenes toman el bloqueo en su
  proceso hijo) toma con `tomar_bloqueo()` un `flock` exclusivo sobre
  `SILO/.ssoo-us.lock` (abierto sin seguir enlaces, en 0600; si no se puede
  abrir, error 30), justo después de validar el entorno. Si lo tiene otra
  ejecución, termina en el acto con el error 24, que es de `ssoo-us`, y dice qué
  proceso lo tiene y desde qué hora (el fichero guarda su PID y la hora). Como
  `validar_entorno` ya ha comprobado los conflictos sin eliminar nada, una
  segunda ejecución sin `--limpiar` puede terminar antes con el 21, si choca con
  lo que la primera ha creado; y la descarga de la imagen base queda fuera del
  bloqueo (cada descarga va a su propio temporal). El sistema suelta el bloqueo
  cuando termina el proceso, aunque lo maten.
  - **Se suelta en cuanto la creación está completa** (`creacion_completada()`,
    que es lo que hay que llamar en vez de poner `o.creacion_completa`): así se
    puede crear otra máquina mientras la primera se configura. Por eso la
    espera y lo que viene después (quitar el medio, el reinicio en frío, la
    instantánea del examen) reconocen cada máquina por el UUID que tenía al
    crearla (`o.uuids`, que anota `crear_dominio`): si otra orden con
    `--limpiar` la ha eliminado y creado de nuevo con el mismo nombre,
    `sustituida()` lo avisa una vez, la da por eliminada y esta ejecución no la
    toca más.
  - **Lo que aparece después de comprobar los conflictos no se toca** (lo ha
    creado una orden que no toma el bloqueo, como `ci-provision`):
    `crear_dominio` mira con `dominfo` que el dominio no exista antes de
    anotarlo y lanzar `virt-install`, y `anotar_disco_nuevo()`, que el disco no
    exista antes de anotarlo y crearlo. En los dos casos, error 21. El
    directorio de cloud-init no se comprueba: los que quedan de máquinas
    eliminadas a mano son normales (`--eliminar-todo` los recoge).

Lo comprueban `test_provision_crear.py` (`TestEjecucionesSimultaneas`) y
`simultaneas.bats`: dos ejecuciones a la vez, la segunda con `--limpiar` o con
`--examen-glusterfs`; crear otra máquina durante la espera de una máquina suelta
y de los nodos del clúster; relanzar con `--limpiar` durante la espera; y un
dominio que aparece justo antes de `virt-install`. Usan `MOCK_ESPERA`,
`MOCK_ESPERA_DE` y `MOCK_APARECE_EN_DOMINFO`.

#### El registro, la contraseña y la IP

- **Un registro de cada ejecución** (`registro.py`), que `ci-provision` no
  tiene: `~/.cache/ssoo-us/provision.log`, fuera del silo (libvirt lo recorre
  como almacén de discos), con 700 en la carpeta y 600 en el fichero, y sin
  seguir enlaces. `ejecutar_provision` lo abre después de leer las opciones
  (con `-h`, `--version` o una opción mal escrita no hay registro; el asistente
  no lo abre, y cada orden que lanza abre el suyo) y `provision()` lo cierra con
  el código de salida. En medio, una línea por hecho, con fecha, hora y PID: la
  orden (`orden_para_el_registro`, con la contraseña de `--ssh-pass` cambiada
  por `***`), cada máquina creada (tras `virt-install`), cada disco (tras
  crearlo), la carpeta de cloud-init y la imagen descargada; cada fichero o
  carpeta eliminado (`borrar_si_existe`, `borrar_ruta`) y cada máquina
  eliminada (todo `virsh undefine` que termina bien, en `virsh()`). Los
  temporales de la descarga de la imagen base (`DESCARGANDO` en el nombre) no
  se anotan. Al terminar mal: el mensaje de un `ErrorProvision`, el nombre de
  la orden externa que falla (`ejecutar_visible` y `ejecutar_recogiendo_errores`,
  sin sus argumentos), cada vez que `virt-install` choca con otra creación y se
  reintenta, el estado de la máquina que no responde tras el reinicio en frío
  (`volver_a_arrancar`) y, en un error de programación, la traza. Los errores 11 y 12 (opciones) salen antes
  de abrirlo y no dejan nada. La carpeta se deja en 700 también si ya existía.
  Una simulación (`--dry-run`) no anota nada como creado, pero sí el borrado de
  la carpeta `.dry-run` de la simulación anterior, que es real. Es un estado del
  proceso (`_REGISTRO`), no de `Opciones`, porque lo usan funciones que no las
  reciben. Al pasar de 1 MiB
  se renombra a `provision.log.1`, que sustituye al anterior: como mucho ocupa
  unos 2 MiB, y no se borra de otra forma (está en la cuenta del alumno). Si no
  se puede escribir, no hay registro y la orden sigue igual. En un fallo
  inesperado, el mensaje pide enviar ese fichero.

Lo comprueban `test_provision_registro.py` y `registro.bats` (una creación, un
fallo a mitad con su marcha atrás, `--limpiar`, la contraseña en una
simulación, la imagen descargada y la copia de ubuntu-base, un `undefine` que
falla, y la ayuda, `--version` y una opción mal escrita, que no dejan registro), y
también el aviso de `--ssh-pass CONTRASEÑA` (abajo). Los tests que
lanzan `provision` fuera de bats le dan un `HOME` temporal
(`entorno_sin_libvirt`), para no escribir en el registro de quien los lanza.

- **Aviso con `--ssh-pass CONTRASEÑA`.** La orden, con la contraseña, la ve
  cualquier usuario del servidor con `ps` mientras se ejecuta, y queda en el
  historial. Con el valor en la orden (no con `-`, ni desde el asistente, que la
  pasa por `CI_PROVISION_SSH_PASS`), `avisar_contrasena_en_la_orden` lo dice por
  la salida de errores y recomienda `--ssh-pass -`. Basta con que uno de los
  `--ssh-pass` lleve un valor distinto de `-`. Sale después de validar las
  opciones (si no valen, solo el error) y antes de `validar_entorno`, que puede
  crear el silo, la clave o la red y descargar la imagen base; también con
  `--dry-run`. Lo que se comprueba en `validar_entorno` (el silo, la red, la IP
  con la red, la clave) da el aviso y después su error. El código de salida no
  cambia. `tools/equivalencia.py` guarda el mismo texto para quitarlo, y un test
  comprueba que coinciden. Lo comprueban
  `test_provision_opciones.py` (`TestContrasenaEnLaOrden`) y un test de
  `registro.bats`. La batería del servidor pasa su contraseña de prueba por el
  entorno.

- **La IP de las máquinas con IP fija.** `--listar` y el asistente dan la IP
  fija del `cip-net.yaml` de la máquina cuando ni el agente ni el DHCP la dan
  (ver «Con IP fija, solo el agente da la IP», abajo), y `acceso` aconseja
  comprobarla con `virsh domifaddr --source agent` o con
  `ssoo-us provision --listar`, no con `--source lease`. Lo comprueban
  `TestIpDeLaMaquina` (`test_provision_gestion.py`) y `test_acceso_maquina.py`.

#### Varias creaciones a la vez en el servidor

Con `--cloud-init`, `virt-install` sube la ISO de cloud-init al silo del
sistema `boot-scratch`, que comparten todos los usuarios. Si otro `virt-install`
está trabajando en él en ese momento, libvirt rechaza la operación con
`pool 'boot-scratch' has asynchronous jobs running`, antes de definir la
máquina. `ci-provision` termina ahí (`set -e`); aquí, `lanzar_virt_install()`
(en `maquina.py`) lo reconoce en los errores de `virt-install`, comprueba que la
máquina no ha llegado a definirse, lo dice en una línea y reintenta tras una
espera de 2 a 10 s, hasta `INTENTOS_VIRT_INSTALL` (5) intentos. La espera sale
de `espera_reintento()`, con un generador propio y el PID como semilla, para
que dos órdenes que han chocado no vuelvan a coincidir; en los tests, la espera
máxima se acorta con `CI_PROVISION_REINTENTO_SECS` (0: sin espera). Si se
agotan, error 38 con lo que ha pasado; la marcha atrás deshace lo creado, como
con cualquier error. Con cualquier otro fallo, `virt-install` muestra sus
errores y `provision` termina con su código.

El mensaje lo escribe el servicio de libvirt (`libvirtd`) en su propio idioma:
`LC_ALL=C` solo cambia el del cliente. Por eso se busca el texto en inglés,
que es el que llega en los servidores de la asignatura aunque alguno tenga
`LANG=es_ES.UTF-8`: libvirt no tiene instalada su traducción al español (no
hay `libvirt.mo` en `/usr/share/locale/es/LC_MESSAGES`). Si se instalara, el
choque dejaría de reconocerse y volvería a ser un fallo inesperado.

Lo comprueban `test_provision_crear.py` (`TestVirtInstallCuandoOtroCreaALaVez`
y `TestEjecutarRecogiendoErrores`) y, con el programa entero, los últimos
tests de `simultaneas.bats` (`MOCK_VIRT_INSTALL_CHOCA` en el `virt-install` de
`mocks-ssoo-us`): el reintento, el error 38 con la marcha atrás y Ctrl+C
durante la espera.

#### Las equivocaciones habituales al escribir la orden

Mensajes propios para lo que el alumno suele escribir mal. Casi todos mantienen
el código de `ci-provision` y solo cambian el texto; los que no, se dicen. Lo
comprueba `test_provision_mensajes_alumno.py`.

- **Una opción con una raya** (`—extra-disks`, `–ram`, `-—extra-disks`: lo que
  deja copiar una orden de un PDF; `RAYAS_OPCION`) da el error 12 con la opción
  escrita con sus guiones (`opcion_sin_raya`: `-h`, y «=» pasa a espacio). En
  `ci-provision` se toma como el nombre de la máquina (error 20).
- **Una opción desconocida** propone la más parecida de `OPCIONES_PROVISION`
  (`difflib`, `sugerir_opcion`), nunca `--si`: se salta las confirmaciones, y
  con las opciones cortas el parecido engaña (`--ip` se parece a `--si`).
  `--ayuda`, en cualquier forma de mayúsculas, remite a `-h` (sigue siendo el
  12; `diagnosis` y `acceso` sí la aceptan).
- **Una opción de `provision` sin el subcomando** (`ssoo-us --extra-disks
  server1`) añade al error 2 de `main` la orden con `provision`, con la
  contraseña de `--ssh-pass` cambiada por `***`.
- **El hueco del usuario de la documentación** (`HUECO_USUARIO_RE`:
  `SU_USUARIO-`, `USUARIO-`, `UVUS-`, sin distinguir mayúsculas) da el error 20
  con su propio mensaje, solo al crear: `--eliminar` no lo mira, para que se
  puedan eliminar las máquinas que ya se llamen así. Crear una máquina cuyo
  nombre empiece así deja de ser posible (en `ci-provision`, válido).
- **`--ssh-pass` sin la contraseña** (`--ssh-pass server1`, `--ssh-pass server1
  IP`): si con `--ssh-pass VALOR` no queda nombre de máquina, o lo que queda
  tiene forma de IP, el error 10 dice que el nombre se ha tomado como
  contraseña, sin repetirla (puede ser una de verdad, y el registro guarda los
  errores). En `ci-provision`, el 10 sin explicación o, con la IP, el 20.
- **Una IP con la máscara** (`192.168.X.2/24`, como sale en
  `network-config`): el error 41 de `provision` y el error de uso de `--ip` en
  `diagnosis` y `acceso` (`error_de_ip`) piden escribirla sin ella.

### Diferencias deliberadas con `ci-diagnosis`

La referencia es `ci-diagnosis` 1.1.0: `ssoo-us diagnosis` y `ssoo-us acceso`
hacen lo mismo salvo lo que se enumera aquí (la herramienta de equivalencia,
en el apartado siguiente).

- **Desde cualquier directorio** (`directorio_a_revisar`, en `diagnosis.py`).
  `ci-diagnosis` revisa siempre el directorio actual. `ssoo-us diagnosis`
  revisa el actual si tiene archivos de cloud-init (también con el nombre mal
  escrito, como los reconoce `comprobar_nombres`, pero no las copias `.sw?` de
  vim) o es un silo que no sea el home (muchos alumnos tienen en el home el
  silo automático de virt-install): así se siguen viendo los fallos B2 de quien
  los creó fuera del silo. Si no, revisa el silo del alumno (`silo_del_alumno`:
  el silo de su home que contiene el directorio actual, `<uvus>-imagenesMV`,
  `~/imagenesMV` o el único de su home; nunca uno de otro
  usuario ni sobre `/`) y lo dice en la cabecera, con el `cd` que hay que hacer
  antes de copiar las soluciones (son relativas a él). Sin silo, revisa el
  actual con un AVISO. Vale con nombre de máquina y sin él (la máquina sale del
  `meta-data` del directorio revisado). Los silos se leen una vez; si libvirt
  no deja listarlos, se elige sin ellos. Con el directorio actual borrado, se
  toma el home. Tests en `test_diagnosis_salida.py`.

- **Las referencias a la FAQ no llevan número**, sino el título o el código del
  fallo (N3, P4...), que sirven en la web y en el PDF y no cambian cuando la FAQ
  se renumera. `diagnosis` (máquina hecha a
  mano que no ha llegado a funcionar) manda a N3 (`faq-user-data`) y `acceso`
  (máquina en la que ya se entraba), a P4 (`faq-publickey`). Como el manual no
  inyecta la clave con `virt-customize`, `acceso` da siempre los pasos de la
  consola; si `root` no tiene contraseña (o no se sabe), con el procedimiento R
  antes. Lo deduce del user-data, que no cambia al dar la contraseña con R: por
  eso dice «si no se la ha dado ya».

- **Las máquinas de `provision`, como tales** (`marcar_de_provision`, en
  `diagnosis_textos.py`). Una máquina es de `provision` si el directorio
  revisado o el silo del alumno (`silo_del_alumno`) tiene `cloudinit-DOMINIO/`
  con algún `cip-*.yaml`, un nombre que el manual no usa, y la última orden de
  `virt-install` de esa máquina en el registro, si la hay, usa esos archivos: la
  carpeta sobrevive a `virsh undefine`, y la máquina puede haberse vuelto a
  crear a mano con el mismo nombre. Es un nodo del clúster si su ficha
  (`MAQUINA-ficha.txt`) lo dice o, sin ficha, si su `cip-user.yaml` formatea
  discos (`fs_setup:`, que solo llevan los nodos). En ellas no se comparan con
  el manual el disco (B3: vale cualquier qcow2, sea cual sea su respaldo y su
  tamaño, porque `provision` parte de la imagen noble, de `gluster-base.qcow2` o
  de la de `--base`), la RAM ni las vCPU, ni la orden de `virt-install`; los
  archivos de cloud-init se buscan en su carpeta, y de ahí salen también la IP
  (sin `cip-net.yaml`, la toma por DHCP: solo de las tablas ARP; `acceso` usa la fija
  si no la dan el DHCP, ARP ni el agente, como en modo de emergencia) y el
  instance-id. En el disco por dentro, varios instance-id no son el D2 (los
  cambia `provision` para personalizar cada copia), y sin IP fija la red es la
  de DHCP. Si a la máquina le falta la clave del alumno, se dan los pasos de
  `acceso` para añadirla (`pasos_anadir_clave_apagada`), no los de volver a
  crearla: provision la dejó funcionando, así que se ha cambiado después, y
  puede tener trabajo del alumno. Si cloud-init falló o no llegó a aplicarse (C1,
  B4), sí se dan los de volver a crearla. Si lo que falta es la clave privada del
  alumno (`sin_su_privada` en `CONTEXTO`), la pública que le queda no sirve: antes
  tiene que generar otra pareja. Lo demás (estado, red, puerto 22, SSH y el
  user-data aplicado) se revisa igual. `pasos_rehacer` no da en ellas los pasos del
  manual (`virsh undefine --remove-all-storage` y crearla desde la imagen noble
  romperían un nodo), sino la orden de su ficha con `--limpiar` y sin `--si`
  (para que se confirme antes de eliminar), y en un nodo avisa de que rehace los
  cuatro; con `--antes`, tampoco se aconseja borrar su disco ni eliminarla a
  mano. Tests en `test_diagnosis_provision.py`.
- **Los discos que faltan** (`comprobar_discos_que_faltan`, en
  `diagnosis_acceso.py`). `diagnosis` y, con la máquina apagada, `acceso` miran
  si existen todos los discos conectados: con uno que falte, `virsh start`
  falla. Si no se puede mirar (permisos), no se da por ausente. Se propone
  `virsh detach-disk --config`, salvo si falta el del sistema: `diagnosis` da
  entonces los pasos para volver a crearla, por si no se puede devolver a su sitio.
  Con la máquina encendida se pide no apagarla todavía (`NO_LA_APAGUE`): QEMU
  sigue teniendo abierto el disco borrado, y su contenido se pierde al apagarla.

### Pruebas de equivalencia con `ci-diagnosis`

`tools/equivalencia_diagnosis.py` carga `ci-diagnosis` (el archivo generado de
`../ci-diagnosis`) y `ssoo-us` en el mismo proceso y ejecuta las dos en 53
situaciones (opciones, `--antes` con todo bien y con distintos fallos,
`--acceso` encendida y apagada, la orden de `virt-install` de su registro...),
con libvirt, ping, el puerto 22, ssh y
guestfish simulados como en `test_diagnosis_salida.py`, y compara la salida,
los errores y el código. Se normalizan el nombre (`./ci-diagnosis` es
`./ssoo-us diagnosis`), la versión, las referencias a la FAQ
(`REFERENCIAS_FAQ`), la línea «(Versión en desarrollo.)», el marcador del
usuario cuando no se conoce (`<uvus>` es `SU_USUARIO`) y los
saltos de línea (el nombre nuevo es más largo y los párrafos se parten en otro
sitio). Tarda unos segundos; con PyYAML:

```bash
.venv/bin/python tools/equivalencia_diagnosis.py
```

Hoy son iguales 50 de las 53, frente a `ci-diagnosis` 1.1.0; las otras tres
(`--ayuda`, `-h` y «desde el home») son una diferencia deliberada
(desde cualquier directorio): un caso con la opción `conocida` se muestra con
«≈» y no cuenta como fallo. Los fuentes de
`diagnosis` son de `ssoo-us`. Si cambia algo en `ci-diagnosis` mientras los
alumnos lo usan, se trae aquí, y esta herramienta dice si las dos siguen
diciendo lo mismo.

## Pruebas en un servidor de la asignatura

Dos baterías, que ejecutan `ssoo-us` de verdad contra libvirt. Parten de las de
`ci-provision` 3.0.3 y `ci-diagnosis` 1.1.0, con `ssoo-us` (el resto de
`provision` reproduce la 3.0.4; la batería no se ha vuelto a cotejar con la de
esa versión). Esperan el programa en el directorio de arriba (`../ssoo-us`;
`SSOO_US=RUTA` lo cambia), así que en el servidor se copian juntos, en un
directorio que pueda leer la cuenta de prueba:

```
DIR/ssoo-us
DIR/tools/pruebas-servidor-provision.sh
DIR/tools/pruebas-servidor-diagnosis.sh
DIR/tools/preparar-cuenta-prueba.sh
```

**`provision`**, con la cuenta de un profesor (crea máquinas en su silo):

```bash
bash DIR/tools/pruebas-servidor-provision.sh a    # validaciones: no crea nada
bash DIR/tools/pruebas-servidor-provision.sh b    # máquinas sueltas, comprobadas por SSH
PREFIJO=pruebas bash DIR/tools/pruebas-servidor-provision.sh c   # el clúster GlusterFS
```

`todas` lanza las tres fases seguidas, y `LIMPIAR=1` pasa `--limpiar` a la fase C
si ya existen sus máquinas. Las demás variables, en la cabecera del script.

- **A**: códigos de error y `--dry-run`.
- **B**: SERVER1 de Ubuntu con DHCP y con IP fija y seis discos, con las
  instantáneas del boletín; Debian 12 con `--ssh-pass` y `--no-root`;
  `--glusterfs` desde Noble y desde ubuntu-base; `--listar` y `--eliminar`.
  Crea `pruebas1`, `pruebasgluster` y `pruebasnoble`.
- **C**: el clúster, comprobado nodo a nodo, con MySQL en Podman sobre el
  volumen disperso (`SIN_MYSQL=1` lo omite; se le dan hasta 5 minutos para
  aceptar conexiones, que puede tardar más de 2 minutos), y los nodos rehechos con
  `--base`. Con `PREFIJO=xxx` el clúster es `xxx-server1`..`4`, para no tocar
  los `server1`..`4` de la cuenta.

Para entrar en las máquinas usa una clave de usar y tirar (en
`~/.ssoo-us-pruebas.XXXXXX`, sin frase), que borra al terminar; al terminar
elimina todo lo que ha creado (`CONSERVAR=1` lo deja). El registro queda en el
silo (`pruebas-servidor-FECHA.log`).

**`diagnosis`**, con una **cuenta de alumno de prueba** (sin `sudo`, con los
grupos de un alumno: `kvm`, `libvirt`), desde la de un profesor:

```bash
sudo -iu CUENTA bash DIR/tools/preparar-cuenta-prueba.sh     # una vez: silo, red, imagen y marca
sudo -iu CUENTA bash DIR/tools/pruebas-servidor-diagnosis.sh a
```

`preparar-cuenta-prueba.sh` deja la marca `~/.ssoo-us-cuenta-de-pruebas`, y la
batería no hace nada en una cuenta sin ella: así no se puede lanzar en una
cuenta que no se haya preparado con `preparar-cuenta-prueba.sh`. Una cuenta
preparada antes de que existiera la marca tiene que repetir
`preparar-cuenta-prueba.sh` una vez (no repite lo que ya tiene). Tampoco
empieza si ya existe alguna de sus máquinas (`CUENTA-server1`, `-server2`,
`-lab`) o el silo `CUENTA-b9`, de otra ejecución: dice cuál y cómo eliminarla.
Son las máquinas y el silo que elimina al terminar, en cualquier fase, así que
solo elimina los que ha creado. En cambio, los discos `server1`, `server2` y
`lab` y los ficheros de cloud-init del silo de la cuenta los borra sean de
quien sean. Lo comprueba `tests/test_pruebas_servidor.py`, con órdenes
simuladas.

- **a**: `--antes`, provocando cada fallo en el silo de la cuenta. No crea
  máquinas.
- **b**: `--acceso`, con la máquina `CUENTA-server1` encendida y apagada (de 10
  a 15 minutos).
- **c**: B8, C2, B10 y C1 con máquinas de verdad (unos 5 minutos).
- **d**: A1 y A2, dentro de una máquina Ubuntu 22.04 con su propio libvirt, para
  no afectar a nadie (de 5 a 10 minutos; la primera vez descarga la imagen).
- **e**: B9, B3 con máquina, D5 y D6 (unos 10 minutos).

Al terminar elimina sus máquinas y deja en el silo de la cuenta solo las
imágenes base (la de 22.04 de la fase d se queda para la próxima vez). El
registro queda en `/tmp/pruebas-ssoo-us-diagnosis-CUENTA-FECHA.log`.
`preparar-cuenta-prueba.sh --quitar` quita el silo y la red de la cuenta (sin
borrar archivos, tampoco la marca).

## Instalación en los servidores

Cómo se instala (`tools/instalar.sh`): en [PROFESORADO.md](PROFESORADO.md).
Para el desarrollo:

- **Cada instalación lleva su versión** (`VERSION`, en `src/base.py`): antes de
  instalar algo nuevo, se sube y se regenera el programa, y se añade su entrada
  a [CHANGELOG.md](CHANGELOG.md). `X.Y.Z`: `Z` para correcciones, `Y` para novedades y `X` si
  cambia la forma de usarlo. Una versión con `-dev` hace que `diagnosis` diga
  «(Versión en desarrollo.)». El instalador no instala un `ssoo-us` distinto
  con la misma versión que el que ya está.
- El instalador se ejecuta como root. Todas sus llamadas a Python llevan `-I`,
  que no carga módulos del directorio actual ni de la carpeta del programa, ni
  lee las variables `PYTHON*` ni la carpeta de módulos del usuario. Antes de
  ejecutar nada comprueba `ssoo-us`, el propio `instalar.sh` y sus dos
  carpetas: tienen que ser de quien lanza `sudo` (`SUDO_UID`; sin `sudo`, el
  usuario actual) o de root, no pueden ser enlaces simbólicos ni admitir
  escritura de grupo ni de otros. Si no, otro usuario podría cambiar lo que se
  ejecuta como root o lo que queda instalado para todos. Si no puede hacer la
  comprobación (falla `find`), no instala. `--quitar` no ejecuta Python ni hace
  la comprobación.
- Los tests del instalador (`tests/test_instalar.py`) instalan en un directorio
  temporal (`DESTINO=RUTA`; `SSOO_US=RUTA` instala otro `ssoo-us`). Prueban
  también los módulos con trampa en el directorio actual, junto a la copia y
  junto a lo ya instalado, y las copias (y el instalador) que otros pueden
  modificar, de otro usuario o enlazadas. Sin ser root no se puede crear una
  carpeta de otro usuario ni una copia de root: eso lo prueba el instalador
  con `sudo` en una máquina virtual.
- `ssoo-us-admin` (la revisión de la cuenta de un alumno por un profesor) no
  está en este repositorio: lo instala la herramienta de los servidores en
  `/usr/local/sbin`, y `tools/instalar.sh --quitar` no lo toca.

`ejecutar_lectura()` lanza cada orden externa en una sesión propia, sin
terminal. `diagnosis` y `acceso` convierten `SIGHUP` y `SIGTERM` en una
salida con código 128 más la señal (`terminar_con_las_senales()`), como
Ctrl+C; con cualquiera de ellas, o si la orden agota su tiempo,
`ejecutar_lectura()` termina la orden con todo lo que haya lanzado.

## Lo que conviene saber antes de tocar el código

- **Al alumno se le trata de usted**, como en el manual: en los mensajes, la
  ayuda, el asistente, la ficha, el README y `docs/`. Su usuario, en los
  ejemplos, es `SU_USUARIO`. `tests/test_tratamiento.py` falla si aparece una
  forma de tú (pronombres, verbos en segunda persona e imperativos con pronombre
  pegado); los imperativos sueltos («revisa», «usa») no los distingue de la
  tercera persona, así que hay que repasarlos a mano.

- **En lo que decide qué se borra, un fallo no es una respuesta vacía.** Para
  preguntar a libvirt, `virsh_lectura()` (devuelve `None` si falla), no
  `virsh_salida()` (devuelve `""`); para las imágenes base, `leer_respaldo()`
  distingue `""` (no tiene) de `None` (no se ha podido leer). Ver las
  diferencias deliberadas («Si no se puede comprobar qué discos están en uso…»).

- **`virsh()` puede lanzar `LibvirtNoContesta`** (error 38) en vez de devolver
  un código. Fuera de la marcha atrás no hace falta capturarla: termina como
  cualquier error. Dentro (`revertir_cambios`), sí: ver las diferencias deliberadas
  («La marcha atrás termina siempre»).

- **`virsh` se ejecuta sin terminal** (`sin_terminal` de `ejecutar()`: una sesión
  nueva). Si hay terminal y el usuario no es root, `virsh` lanza `pkttyagent` y lo
  espera; con la orden en segundo plano (`&`, o Ctrl+Z y `bg`), el sistema los
  detiene, y a `ssoo-us` con ellos, así que tampoco actúa el límite de
  `virsh()`. Las señales de la terminal no llegan a `virsh`: con Ctrl+C, lo
  termina `ssoo-us`. Lo comprueba `tests/test_provision_segundo_plano.py`. A un
  `virsh` que un script lance con `timeout` le pasa lo mismo: ahí, `timeout
  --foreground`.

- **Con IP fija, solo el agente da la IP** (en los servidores de la
  asignatura, con libvirt 8.0): `virsh domifaddr --source lease` y
  `--source arp` vuelven vacíos, porque la IP no sale del DHCP de la red. Por
  eso `ip_dominio` (`--listar` y el asistente), si el agente aún no contesta y
  el DHCP no la conoce, da la IP fija del `cip-net.yaml` de la máquina en el
  silo (`ip_fija_de`), y lo que se aconseja al alumno es `--source agent`.

- **`diagnosis` y `acceso` solo leen.** Sus órdenes externas, solo con
  `ejecutar_lectura()` (lista blanca: `qemu-img`, `ssh-keygen`, `ssh`,
  `ssh-add`, `ping`, `guestfish`, `virt-cat`, `virt-ls`), y libvirt con
  `openReadOnly`. Lo comprueban los tests de `test_diagnosis_solo_lee.py` sobre
  `src/diagnosis*.py` y `src/acceso.py`: no pueden llamar a nada de
  `provision`; lo que tengan que compartir (como `IMAGEN_NOBLE` o
  `PASS_CONSOLA`) va en `base.py`.
- **`virsh`, solo para preguntar al agente QEMU** (`acceso`, para leer el
  `authorized_keys` de una máquina encendida y su user-data en
  `/var/lib/cloud/instance/user-data.txt`, para saber si `root` tiene
  contraseña: si no la tiene, como en las hechas a mano, antes de la consola se
  le manda al procedimiento R de la FAQ; la contraseña no se muestra nunca): `ejecutar_lectura()` lo admite
  únicamente con la forma `virsh -c URI qemu-agent-command DOMINIO --timeout N
  JSON` y con las órdenes de `ORDENES_AGENTE` (abrir un archivo en modo `r`,
  leerlo, cerrarlo, y las IPs). Nunca `guest-exec` ni escribir. La conexión de
  solo lectura de libvirt no deja hablar con el agente; `virsh` usa la del
  alumno (grupo `libvirt`).
- **Cómo se nombra a sí mismo.** `provision` escribe la orden como la llamaron
  (`orden_provision()`, el `$0` de `ci-provision.sh`), salvo si se encontró en
  el `PATH`: entonces sin la ruta, `ssoo-us provision`, aunque Python reciba
  `/usr/local/bin/ssoo-us` (`nombre_programa()`). `diagnosis` escribe siempre
  `ssoo-us diagnosis`, que es como se usa instalado (como `ci-diagnosis`
  escribía siempre `./ci-diagnosis`, que se descargaba en el silo). Para volver
  a lanzarse (el asistente), `ruta_del_programa()`.
- **Órdenes externas de `provision`, solo con `ejecutar()`** (`base.py`): sin teclado (la
  entrada es `/dev/null` salvo que se le pase texto), con `LC_ALL=C` (algunos
  servidores responden en español) y con `LIBVIRT_DEFAULT_URI=qemu:///system`
  (sin sesión de login, o con la variable heredada, `virsh` se conectaría a
  `qemu:///session` y no vería ninguna máquina).
- **Errores de `provision`:** `fallar(código, mensaje)` lanza `ErrorProvision`,
  que `provision()` convierte en «ERROR [código] mensaje» por la salida de
  errores y en el código de salida, como `error` en `ci-provision.sh`. La ayuda
  y `--version` terminan con `FinProvision(0)`. En los mensajes, la orden es
  `orden_provision()` («./ssoo-us provision»), donde `ci-provision.sh` ponía `$0`.
- **Salida por líneas:** `main()` pone la salida y los errores en modo
  `line_buffering`, para que se mezclen en el mismo orden que en bash.
- **Como bash con `LC_ALL=C`:** los nombres, el tamaño y los números se validan
  solo con caracteres ASCII (`re.fullmatch` con clases `[A-Za-z0-9]`, nunca
  `\w` ni `str.isdigit`), y `decimal()` solo admite cifras (`int()` aceptaría
  espacios, `+` o `1_0`).
- **Órdenes que escriben en la terminal** (`qemu-img create`, `wget`, `curl`,
  `cp`): con `ejecutar_visible()`, que no captura sus errores (ni su salida, si
  se pide), como hace `ci-provision.sh`. `virt-install`, con
  `ejecutar_recogiendo_errores()`: su salida va a la terminal y sus errores se
  recogen y se muestran al terminar, para reconocer el choque en `boot-scratch`
  (más arriba, en «Varias creaciones a la vez en el servidor»).
- **`set -e` y la marcha atrás:** si falla una orden de la que no se espera que
  falle, `FalloInesperado(código)`; Ctrl+C, SIGTERM y SIGHUP, `Interrumpido`.
  `provision()` los convierte, como el `trap al_salir EXIT` de bash, en el
  mensaje que toque y deshace lo creado en esta ejecución (los dominios se
  registran antes de lanzar `virt-install`; los discos, antes de crearlos),
  salvo que la creación ya esté completa.
- **Orden de recorrido:** bash recorre sus tablas asociativas en el orden de su
  hash; aquí se recorren ordenadas. Solo se nota en el orden de varios motivos
  de «es la imagen base de…» en un mismo mensaje (`filtrar_borrables`).
- **Códigos de salida.** Los de `provision` son los de `ci-provision.sh` (10 a
  45, 70 y 71), más el 24 (otra ejecución en el silo), el 32 (sin espacio en
  el silo), el 36 (la imagen cloud del silo ya se ha usado como disco), el 72
  (creada, pero sin confirmar la configuración) y el 141 (la salida cortada),
  que son de
  `ssoo-us` (ver las diferencias deliberadas); los de
  `diagnosis` y `acceso`, 0, 1 y 2 (los de `ci-diagnosis`),
  más el 130 con Ctrl+C. `ssoo-us`
  sin subcomando, o con uno que no existe, sale con 2. `diagnosis` y `acceso` se
  lanzan desde `revisar()` (`main.py`), que convierte Ctrl+C en «Interrumpido.» y
  130, una salida cortada (`| head`) en 141 sin mensaje, y cualquier otra
  excepción (de libvirt, de programación) en un mensaje con su tipo y su texto,
  sin traza, y el 2 (con `--depurar`, también la traza, porque estas órdenes
  solo leen y no dejan registro); SIGHUP y SIGTERM salen con `SystemExit(128 + señal)`
  (`terminar_con_las_senales`). Al recorrer las máquinas del servidor, solo se
  salta la que da «la máquina no existe» (`_ya_no_existe`, código 42 de libvirt):
  cualquier otro error llega a `revisar()`.
