# --- diagnosis: opciones y flujo -----------------------------------------------

USO_DIAGNOSIS = """\
Uso: ssoo-us diagnosis [serverX] [--antes | --acceso] [--ip IP]

Revisa la construcción de una máquina virtual con cloud-init (manual,
sección 5.4) y dice qué falla. Revisa el directorio actual si es un silo o
tiene archivos de cloud-init; si no (por ejemplo, desde su directorio
personal), su silo (~/imagenesMV o el que tenga).

  serverX     la máquina que quiere revisar: server1, 1 o SU_USUARIO-server1.
              Si no la indica, se toma del local-hostname de meta-data.
  --antes     revisión antes de virt-install (silo, red, imagen, archivos,
              claves).
  --acceso    revisión de una máquina ya creada, en cinco bloques: la
              máquina y su red, su disco, las claves SSH y el acceso, la
              orden de virt-install y los archivos de cloud-init.
  --ip IP     la IP de la máquina, si no es la de su network-config.
  --depurar   si falla la herramienta, muestra el detalle para el profesor.
  --version   muestra la versión.
  -h          muestra esta ayuda (también --ayuda).

Solo lee: no cambia archivos, no arranca ni apaga máquinas y no muestra
nunca su clave privada. Código de salida: 0 sin errores, 1 si hay algún
ERROR, 2 si la herramienta no ha podido hacer la revisión, 130 si la
interrumpe con Ctrl+C.
"""


class ErrorDeUso(Exception):
    pass


def error_de_ip(valor):
    """El error de una --ip que no vale; con la máscara (192.168.7.9/24, como sale
    en network-config), se pide quitarla."""
    sin_mascara = valor.split("/", 1)[0]
    if "/" in valor:
        try:
            ipaddress.ip_address(sin_mascara)
            return "«%s» lleva la máscara; escriba solo la IP: %s." % (valor, sin_mascara)
        except ValueError:
            pass
    return "«%s» no es una dirección IP." % valor


def analizar_argumentos(argv):
    opciones = {"maquina": None, "modo": None, "ip": None,
                "ayuda": False, "version": False, "depurar": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--ayuda", "-h", "--help"):
            opciones["ayuda"] = True
        elif a == "--version":
            opciones["version"] = True
        elif a == "--depurar":   # lo usa revisar() (main.py): la traza de un fallo
            opciones["depurar"] = True
        elif a in ("--antes", "--acceso"):
            if opciones["modo"] and opciones["modo"] != a[2:]:
                raise ErrorDeUso("--antes y --acceso no pueden ir juntas.")
            opciones["modo"] = a[2:]
        elif a == "--ip" or a.startswith("--ip="):
            if a == "--ip":
                i += 1
                if i == len(argv):
                    raise ErrorDeUso("falta la IP después de --ip.")
                valor = argv[i]
            else:
                valor = a[len("--ip="):]
            try:
                opciones["ip"] = ipaddress.ip_address(valor)
            except ValueError:
                raise ErrorDeUso(error_de_ip(valor))
        elif a.startswith("-"):
            raise ErrorDeUso("opción desconocida: %s (las opciones empiezan por "
                             "dos guiones)." % a)
        elif opciones["maquina"] is None:
            opciones["maquina"] = a
        else:
            raise ErrorDeUso("sobra «%s»: indique una sola máquina." % a)
        i += 1
    return opciones


def normalizar_maquina(nombre, uvus):
    """server1, 1 o <uvus>-server1 → server1."""
    if nombre is None:
        return None
    if nombre.startswith(uvus + "-"):
        nombre = nombre[len(uvus) + 1:]
    if nombre.isdigit():
        nombre = "server" + nombre
    return nombre


# Copias de intercambio de vim (.user-data.swp): no son archivos de cloud-init,
# aunque _base_de_nombre las reconozca para avisar de ellas en el silo
INTERCAMBIO_RE = re.compile(rb"\.sw[a-p]$")


def tiene_archivos_de_cloud_init(directorio):
    """Algún user-data, meta-data o network-config, también con el nombre mal
    escrito (user-data.txt, Meta_Data...: los que reconoce comprobar_nombres),
    sin contar las copias de intercambio de los editores."""
    try:
        entradas = os.listdir(os.fsencode(directorio))
    except OSError:
        return False
    return any(_base_de_nombre(e) in ARCHIVOS_CI and not INTERCAMBIO_RE.search(e)
               for e in entradas)


def con_tilde(ruta, home):
    """/home/u/imagenesMV → ~/imagenesMV, para los mensajes."""
    ruta_r, home_r = _real(ruta), _real(home)
    if ruta_r == home_r:
        return "~"
    if _dentro_de(ruta_r, home_r):
        return "~" + ruta_r[len(home_r):]
    return ruta


def silo_del_alumno(silos, uvus, home, actual):
    """El silo del alumno, o None. Por orden: el silo de su home que contiene
    el directorio actual (está en un subdirectorio suyo); su silo
    <uvus>-imagenesMV; ~/imagenesMV; el único silo de su home. El home en
    sí no cuenta: muchos alumnos tienen ahí el silo automático que crea
    virt-install (sección 5.2 del manual)."""
    home_r, actual_r = _real(home), _real(actual)
    de_su_home = [s for s in silos if s.real and s.real != home_r
                  and _dentro_de(s.real, home_r) and os.path.isdir(s.real)]
    contienen = [s for s in de_su_home if _dentro_de(actual_r, s.real)]
    if contienen:
        return max(contienen, key=lambda s: len(s.real)).real
    for s in silos:
        if (s.nombre == "%s-imagenesMV" % uvus and s.real and s.real != home_r
                and os.path.isdir(s.real)):
            return s.real
    propio = os.path.join(home, "imagenesMV")
    if os.path.isdir(propio):
        return propio
    if len(de_su_home) == 1:
        return de_su_home[0].real
    return None


def directorio_actual(home):
    """os.getcwd(), o el home si el directorio en que estaba se ha borrado
    (entonces se revisa su silo, como desde el home)."""
    try:
        return os.getcwd()
    except OSError:
        return home


def directorio_a_revisar(silos, uvus, home, actual):
    """El directorio que se revisa y las líneas que lo explican en la cabecera
    (vacías si es el actual).

    - El actual, si tiene archivos de cloud-init (si no es un silo, el bloque
      «Directorio y silo» da el B2: es justo lo que hay que ver) o es un silo
      que no sea el home.
    - Si no, el silo del alumno (silo_del_alumno), y se dice desde dónde se
      ejecutan las órdenes de las soluciones: son relativas a él.
    - Si no tiene ninguno, el actual, con un AVISO; el bloque «Directorio y
      silo» dice cómo crearlo."""
    real, home_r = _real(actual), _real(home)
    if tiene_archivos_de_cloud_init(actual):
        return actual, []
    if real != home_r and any(s.real == real for s in silos):
        return actual, []
    silo = silo_del_alumno(silos, uvus, home, actual)
    if silo is None:
        return actual, ["AVISO: no tiene silo (~/imagenesMV, sección 5.2 del manual, "
                        "«Silo»): se revisa el directorio actual (%s)." % con_tilde(actual, home)]
    if _real(silo) == real:
        return actual, []
    return silo, ["Se revisa %s (usted está en %s)." % (con_tilde(silo, home),
                                                          con_tilde(actual, home)),
                  "Las órdenes de las soluciones son para ese directorio: antes, cd %s"
                  % con_tilde(silo, home)]


def diagnosticar_archivos(uvus, directorio, maquina, clave, red):
    """Los tres archivos de cloud-init. Devuelve (resultados, máquina, IP)."""
    res, ip = [], None
    for nombre, (r, datos) in comprobar_nombres(directorio).items():
        res += r
        if datos is None:
            continue
        r, texto = comprobar_texto(nombre, datos)
        res += r
        if texto is None:
            continue
        if nombre == "user-data":
            res += comprobar_user_data(texto, clave)
        elif nombre == "meta-data":
            r, meta = comprobar_meta_data(texto, uvus, maquina)
            res += r
            if maquina is None and isinstance(meta, dict) and meta.get("local-hostname"):
                maquina = str(meta["local-hostname"])
        else:
            r, ip = comprobar_network_config(texto, red)
            res += r
    return res, maquina, ip


def diagnosticar_antes(uvus, home, directorio, maquina, conn=None, silos=None, actual=None):
    """Comprobaciones antes de virt-install.

    Sin conexión (conn=None) solo se revisan los archivos y las claves: lo usan
    los tests de esas partes. silos: los ya leídos (si no, se leen aquí).
    actual: el directorio en que está el alumno, si no es el revisado.
    Devuelve (informe, máquina, existe la máquina).
    """
    informe = Informe()
    CONTEXTO.clear()
    CONTEXTO.update(uvus=uvus, maquina=maquina)
    res_claves, clave = comprobar_claves(home)
    red, existe = None, False
    if conn is not None:
        if silos is None:
            silos = leer_silos(conn)
        informe.bloque("Entorno compartido", comprobar_entorno_compartido(silos, home))
        informe.bloque("Directorio y silo", comprobar_silo(silos, uvus, home, directorio,
                                                           actual))
        res_red, red = comprobar_red(conn, uvus)
        informe.bloque("Red", res_red)
    res_archivos, maquina, ip = diagnosticar_archivos(uvus, directorio, maquina, clave, red)
    CONTEXTO.update(maquina=maquina, ip=ip)
    marcar_de_provision(directorio, uvus, maquina, home,
                        [silo_del_alumno(silos or [], uvus, home, actual or directorio)])
    if conn is not None:
        informe.bloque("Imagen y disco", comprobar_imagen_y_disco(directorio, maquina))
    informe.bloque("Archivos de cloud-init", res_archivos)
    informe.bloque("Claves SSH", res_claves)
    if conn is not None:
        res_nombres, existe = comprobar_nombres_libres(conn, uvus, home, directorio,
                                                       maquina, ip, red)
        if not res_nombres and maquina is None:
            res_nombres = [omitida("Nombre de la máquina: no se sabe qué máquina es "
                                   "(indíquela: ssoo-us diagnosis server1)")]
        informe.bloque("Nombres libres", res_nombres)
        if maquina and not existe:
            anterior = comprobar_intento_anterior(home, uvus, "%s-%s" % (uvus, maquina))
            if anterior:
                informe.bloque("Último virt-install", anterior)
        informe.bloque("Permisos", comprobar_permisos(directorio))
    return informe, maquina, existe


def _meta_del_silo(directorio, archivo="meta-data"):
    """(local-hostname, instance-id) de meta-data, o (None, None)."""
    datos = leer_bytes(os.path.join(directorio, archivo))
    if datos is None or yaml is None:
        return None, None
    try:
        meta = yaml.safe_load(datos.decode("utf-8", "replace").lstrip("\ufeff"))
    except yaml.YAMLError:
        return None, None
    if not isinstance(meta, dict):
        return None, None
    host, iid = meta.get("local-hostname"), meta.get("instance-id")
    return (str(host) if host else None), (str(iid) if iid else None)


def _ip_de_network_config(directorio, archivo="network-config"):
    """La IP fija de network-config: la de enp1s0 o, si no la tiene, la de la
    primera interfaz (con eth0 la máquina no la tendrá, pero es la que se espera)."""
    datos = leer_bytes(os.path.join(directorio, archivo))
    if datos is None or yaml is None:
        return None
    try:
        ethernets = yaml.safe_load(datos.decode("utf-8", "replace"))["ethernets"]
        nombres = [INTERFAZ_VM] + [n for n in ethernets if n != INTERFAZ_VM]
        for nombre in nombres:
            if isinstance(ethernets.get(nombre), dict):
                for direccion in _como_lista(ethernets[nombre].get("addresses")):
                    try:
                        return ipaddress.ip_interface(str(direccion)).ip
                    except ValueError:
                        continue
    except Exception:
        pass
    return None


def diagnosticar_acceso(uvus, home, directorio, maquina, conn, ip_forzada=None):
    """Revisión de una máquina ya creada, en cinco bloques: 1, la máquina y su red;
    2, su disco; 3, las claves SSH y el acceso; 4, la orden de virt-install con la
    que se creó, y 5, los archivos de cloud-init del silo."""
    informe = Informe()
    nombre = "%s-%s" % (uvus, maquina)
    CONTEXTO.clear()
    CONTEXTO.update(uvus=uvus, maquina=maquina, directorio=directorio)
    dominio = buscar_dominio(conn, nombre)
    if dominio is None:
        informe.bloque("Máquina", [error(
            "No existe la máquina %s" % nombre,
            arreglo="si todavía no la ha creado, revise antes su trabajo con "
                    "ssoo-us diagnosis --antes.", seccion="instanciar")])
        return informe
    m = Maquina(dominio)
    res_red, red = comprobar_red(conn, uvus)
    try:
        silo = silo_del_alumno(leer_silos(conn), uvus, home, directorio)
    except Exception:
        silo = None     # sin la lista de silos, solo se busca en el directorio revisado
    carpeta = marcar_de_provision(directorio, uvus, maquina, home, [silo])
    res_claves, clave = comprobar_claves(home)      # si es de provision, da otros pasos

    # La IP: la indicada, la de network-config si es de esta máquina, o la de ARP.
    # En una máquina de provision, la de sus archivos, que son solo suyos.
    ip, origen = ip_forzada, "--ip"
    if carpeta:
        _, iid = _meta_del_silo(carpeta, "cip-meta.yaml")
        if ip is None:
            ip = _ip_de_network_config(carpeta, "cip-net.yaml")
            origen = "%s/cip-net.yaml" % os.path.basename(carpeta)
    else:
        _, iid = _meta_del_silo(directorio)
    if ip is None and not carpeta and iid == nombre:
        ip, origen = _ip_de_network_config(directorio), "network-config"
    if ip is None and m.encendida:
        ip, origen = ip_por_arp(dominio), "las tablas ARP del servidor"
    CONTEXTO["ip"] = ip

    # 1. La máquina y su red
    maquina_y_red = comprobar_maquina(m, uvus) + res_red
    acceso, entra = [], False
    if m.encendida:
        if ip is None:
            if carpeta:
                motivo = ("la creó ssoo-us provision sin IP fija y no aparece en las tablas "
                          "ARP del servidor (si acaba de arrancar, espere un minuto; ssoo-us "
                          "provision --listar le da la que tiene)")
            elif iid == nombre:
                motivo = "network-config no tiene una dirección IP válida"
            elif iid:
                motivo = "el meta-data del silo es de otra máquina (%s)" % iid
            else:
                motivo = "no hay meta-data en este directorio"
            maquina_y_red.append(omitida(
                "No se sabe la IP de la máquina: %s. Indíquela con --ip" % motivo))
            acceso.append(omitida("Acceso por SSH: no se sabe la IP de la máquina"))
        else:
            res_con, abierto = comprobar_conectividad(ip)
            maquina_y_red += [ok("IP %s (de %s)" % (ip, origen))] + res_con
            if abierto:
                cifrada, en_agente = estado_de_la_clave(home)
                acceso, entra = comprobar_ssh(ip, home, cifrada, en_agente, maquina)
            else:
                acceso.append(omitida("Acceso por SSH: el puerto 22 no responde "
                                      "(bloque 1)"))
    else:
        estado = "apagada" if m.apagada else NOMBRES_ESTADO.get(m.estado, str(m.estado))
        maquina_y_red.append(omitida("Conectividad: la máquina está %s" % estado))
        acceso.append(omitida("Acceso por SSH: la máquina está %s" % estado))
    informe.bloque("1. Máquina y red", maquina_y_red)

    # 2. Su disco: por fuera siempre; por dentro, solo apagada
    informe.bloque("2. Disco", revisar_disco(conn, m, clave, directorio, iid, red, entra,
                                             carpeta))

    # 3, 4 y 5
    informe.bloque("3. Claves SSH y acceso", res_claves + acceso)
    informe.bloque("4. Orden de virt-install", comprobar_orden(home, uvus, nombre))
    if carpeta:
        res_archivos = archivos_de_provision(carpeta)
    else:
        res_archivos, _, _ = diagnosticar_archivos(uvus, directorio, maquina, clave, red)
    informe.bloque("5. Archivos de cloud-init (en el silo)", res_archivos)
    compactar_rehacer(informe.todos())
    return informe


def archivos_de_provision(carpeta):
    """Los archivos de cloud-init de una máquina de provision: los genera él, así
    que solo se dice dónde están (sin network-config, la IP es por DHCP)."""
    rs = []
    for archivo, cip in ARCHIVOS_PROVISION:
        ruta = os.path.join(os.path.basename(carpeta), cip)
        if os.path.isfile(os.path.join(carpeta, cip)):
            rs.append(ok("%s: %s (lo genera ssoo-us provision)" % (archivo, ruta)))
        elif archivo == "network-config":
            rs.append(ok("Sin network-config: la IP es por DHCP"))
        else:
            rs.append(omitida("%s: no está %s, no se revisa" % (archivo, ruta)))
    return rs


def revisar_disco(conn, maquina, clave, directorio, iid, red, entra=False, carpeta=None):
    if not maquina.discos:
        return [error("La máquina no tiene ningún disco", fallo="C1",
                      efecto="no puede arrancar.", arreglo=pasos_rehacer(),
                      seccion="instanciar")]
    disco = maquina.discos[0]
    rs = [ok("Disco de la máquina: %s" % disco)]
    if not os.path.exists(disco):
        return rs + [error("No existe el disco de la máquina", fallo="B3",
                           detalle=["Si lo ha movido o cambiado de nombre, no hace falta volver a "
                                    "crear la máquina: devuélvalo a su sitio."]
                           + ([NO_LA_APAGUE] if maquina.encendida else []),
                           efecto="la máquina no puede arrancar.",
                           arreglo=pasos_rehacer(), seccion="instanciar")]
    faltan = comprobar_discos_que_faltan(maquina, CONTEXTO.get("maquina") or maquina.nombre)
    rs += faltan
    por_fuera, falta_respaldo = comprobar_disco_cow(disco, None,
                                                    existe_maquina=True)
    rs += por_fuera
    if maquina.encendida:
        if entra:
            rs.append(omitida("Por dentro: no hace falta revisarlo, puede entrar en la "
                              "máquina"))
        elif faltan:
            rs.append(omitida("Por dentro: solo se puede revisar con la máquina apagada, y antes "
                              "tiene que copiar lo que necesite"))
        else:
            rs.append(omitida(
                "Por dentro: para revisarlo, apáguela (virsh shutdown %s), espere a que "
                "virsh domstate %s diga «shut off» y vuelva a ejecutar ssoo-us diagnosis"
                % (maquina.nombre, maquina.nombre)))
        return rs
    if not maquina.apagada:
        rs.append(omitida("Por dentro: la máquina tiene que estar apagada (virsh "
                          "shutdown %s)" % maquina.nombre))
        return rs
    if falta_respaldo:
        return rs
    for d in conn.listAllDomains(0):
        try:
            activa = d.name() != maquina.nombre and d.isActive()
        except Exception as e:
            if not _ya_no_existe(e):
                raise   # cualquier otro fallo: la revisión no se da por buena
            continue    # su dueño la ha eliminado después de listarla
        if activa and disco in discos_de(d):
            return rs + [error(
                "El disco lo está usando la máquina encendida %s" % d.name(),
                fallo="C2", efecto="las dos máquinas acabarían estropeando el disco.",
                arreglo="cada máquina necesita su propio disco. Apague %s (virsh shutdown "
                        "%s) y no la arranque a la vez que esta." % (d.name(), d.name()),
                seccion="instanciar")]
    previo = comprobar_libguestfs()
    if previo is not None and previo.estado == ERROR:
        return rs + [previo]
    archivos, instancias, problema = leer_disco(disco)
    if problema is not None:
        return rs + [problema]
    actual = leer_bytes(os.path.join(carpeta, "cip-user.yaml") if carpeta
                        else os.path.join(directorio, "user-data"))
    actual = actual.decode("utf-8", "replace") if actual is not None else None
    rs += [ok("Por dentro: disco leído (con la máquina apagada)")] + ([previo] if previo
                                                                     else [])
    return rs + comprobar_disco(archivos, instancias, clave, actual, iid, red)


def diagnosis(argv=None):
    """ssoo-us diagnosis ARGUMENTOS. Devuelve el código de salida (la
    codificación de la salida ya la ha preparado main())."""
    argv = sys.argv[2:] if argv is None else argv
    try:
        opciones = analizar_argumentos(argv)
    except ErrorDeUso as e:
        print("ssoo-us diagnosis: %s" % e, file=sys.stderr)
        print("Consulte la ayuda con: ssoo-us diagnosis -h", file=sys.stderr)
        return 2
    if opciones["ayuda"]:
        print(USO_DIAGNOSIS, end="")
        return 0
    if opciones["version"]:
        print("%s %s" % (PROGRAMA, VERSION))
        return 0
    # El usuario de la cuenta, no el de las variables de entorno. Para las
    # pruebas locales se puede fijar con CI_DIAGNOSIS_USUARIO.
    uvus = (os.environ.get("CI_DIAGNOSIS_USUARIO")
            or pwd.getpwuid(os.getuid()).pw_name)
    home = os.path.expanduser("~")
    maquina = normalizar_maquina(opciones["maquina"], uvus)
    try:
        conn = abrir_conexion()
    except SinLibvirt as e:
        print("ssoo-us diagnosis: %s." % e, file=sys.stderr)
        print("Sin libvirt no se puede hacer la revisión: avise al profesor.",
              file=sys.stderr)
        return 2
    try:
        # Los silos, una vez. Si libvirt no deja listarlos, se elige sin ellos
        # (con --antes, diagnosticar_antes los vuelve a pedir y lo dirá)
        try:
            silos = leer_silos(conn)
        except Exception:
            silos = None
        actual = directorio_actual(home)
        directorio, nota_directorio = directorio_a_revisar(silos or [], uvus, home, actual)
        if maquina is None:
            maquina = normalizar_maquina(_meta_del_silo(directorio)[0], uvus)
        modo = opciones["modo"]
        if modo is None:
            existe = maquina is not None and buscar_dominio(
                conn, "%s-%s" % (uvus, maquina)) is not None
            modo = "acceso" if existe else "antes"
        if modo == "acceso":
            if maquina is None:
                print("ssoo-us diagnosis: indique qué máquina quiere revisar "
                      "(por ejemplo: ssoo-us diagnosis server1 --acceso).", file=sys.stderr)
                return 2
            informe = diagnosticar_acceso(uvus, home, directorio, maquina, conn,
                                          opciones["ip"])
        else:
            informe, maquina, _ = diagnosticar_antes(uvus, home, directorio, maquina, conn,
                                                     silos, actual)
    finally:
        try:
            conn.close()
        except Exception:
            pass

    servidor = os.uname().nodename.split(".")[0]
    print("ssoo-us diagnosis %s · %s · usuario: %s · máquina: %s" % (
        VERSION, servidor, uvus, "%s-%s" % (uvus, maquina) if maquina else "sin determinar"))
    if modo == "acceso":
        print("Modo: revisión de la máquina ya creada (--acceso)")
        if CONTEXTO.get("de_provision"):
            print("Máquina creada con ssoo-us provision: se revisa como tal")
        if opciones["modo"] is None:
            print("(La máquina ya existe. Para revisarla como antes de crearla: --antes)")
    else:
        print("Modo: antes de virt-install (--antes)")
    for linea in nota_directorio:
        print(linea)
    if "dev" in VERSION:
        print("(Versión en desarrollo.)")
    print()
    for linea in formatear_informe(informe, usar_color(sys.stdout)):
        print(linea)
    return informe.codigo_salida()
