# --- Imágenes de partida (--imagen) ------------------------------------------

# Las dos imágenes cloud se descargan al silo si faltan, con el nombre y desde
# la URL que dan los boletines.
#   noble        Ubuntu 24.04: SERVER1 y nodos GlusterFS del boletín 2
#   debian12     Debian 12, si se prefiere a Ubuntu
#   ubuntu-base  la imagen del boletín 1 que dejan los profesores en
#                /home/ssoo-shared; solo para la base GlusterFS, si se quiere
#                hacer como la construcción manual del boletín (epígrafe 2.4),
#                sobre una copia suya en el silo
# IMAGEN_NOBLE, el nombre de la primera, está en base.py: diagnosis lo comparte
URL_NOBLE = "https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img"
IMAGEN_DEBIAN = "debian12.qcow2"
URL_DEBIAN = ("https://cloud.debian.org/images/cloud/bookworm/latest/"
              "debian-12-generic-amd64.qcow2")
# Sumas publicadas junto a cada imagen, para comprobar la descarga
SUMAS_NOBLE = "https://cloud-images.ubuntu.com/noble/current/SHA256SUMS"
SUMAS_DEBIAN = "https://cloud.debian.org/images/cloud/bookworm/latest/SHA512SUMS"
IMAGEN_DEFECTO = "noble"                # máquinas sueltas
IMAGEN_DEFECTO_GLUSTER = "noble"        # --glusterfs y --gluster-cluster


def variante_de_imagen(imagen):
    """Variante de SO que se declara a virt-install para cada imagen."""
    return "debian12" if imagen == "debian12" else "ubuntu24.04"


def descripcion_imagen(imagen):
    """Nombre legible de cada imagen, para los mensajes."""
    return {"noble": "Ubuntu 24.04 (imagen cloud)",
            "debian12": "Debian 12 (imagen cloud)",
            "ubuntu-base": "Ubuntu 24.04 (ubuntu-base.qcow2 del boletín 1)"}.get(imagen, "")


def elegir_imagen(o):
    """Fija o.imagen, o.base_img, o.base_img_url, o.base_img_sumas y o.os_variant
    a partir de --imagen. Con --base, el fichero es ese; su tipo lo da --imagen
    si se indica y, si no, se deduce más tarde del propio fichero."""
    gluster = o.glusterfs or o.cluster

    if o.base_opt:
        o.base_img = os.path.join(o.silo, o.base_opt)
        o.base_img_url = ""
        o.base_img_sumas = ""
        if o.imagen_opt:
            if o.imagen_opt not in ("noble", "debian12", "ubuntu-base"):
                fallar(10, "La imagen '%s' (--imagen) no existe. Con --base, indique de cuál sale\n"
                           "el fichero: noble (Ubuntu 24.04), debian12 o ubuntu-base."
                       % o.imagen_opt)
            o.imagen = o.imagen_opt
            o.os_variant = variante_de_imagen(o.imagen)
        return

    o.imagen = o.imagen_opt or (IMAGEN_DEFECTO_GLUSTER if gluster else IMAGEN_DEFECTO)
    if o.imagen == "noble":
        o.base_img = os.path.join(o.silo, IMAGEN_NOBLE)
        o.base_img_url, o.base_img_sumas = URL_NOBLE, SUMAS_NOBLE
    elif o.imagen == "debian12":
        o.base_img = os.path.join(o.silo, IMAGEN_DEBIAN)
        o.base_img_url, o.base_img_sumas = URL_DEBIAN, SUMAS_DEBIAN
    elif o.imagen == "ubuntu-base":
        if not gluster:
            fallar(10, "--imagen ubuntu-base solo sirve para la imagen base GlusterFS (--glusterfs o\n"
                       "--gluster-cluster). Para una máquina suelta use noble (Ubuntu 24.04) o debian12.")
        o.base_img = o.ubuntu_base_compartida
        o.base_img_url = o.base_img_sumas = ""
    else:
        fallar(10, "La imagen '%s' (--imagen) no existe. Elija una de estas:\n"
                   "  noble        Ubuntu 24.04 (por defecto)\n"
                   "  debian12     Debian 12\n"
                   "  ubuntu-base  la del boletín 1, solo para la base GlusterFS" % o.imagen)
    o.os_variant = variante_de_imagen(o.imagen)


# --- qemu-img ------------------------------------------------------------------

QEMU_INFO_LIMITE = 60


def qemu_img_info(orden, ruta):
    """ejecutar(orden) para un «qemu-img info» de RUTA, con su límite de tiempo:
    si no contesta, error 38."""
    try:
        return ejecutar(orden, timeout=QEMU_INFO_LIMITE)
    except TiempoAgotado:
        fallar(38, "«qemu-img info» no ha contestado en %d s al leer %s (el servidor puede estar\n"
                   "muy cargado), así que no se sigue adelante. Vuelva a intentarlo dentro de un "
                   "rato;\nsi sigue pasando, avise a su profesor." % (QEMU_INFO_LIMITE, ruta))


def qemu_info(ruta, forzar=True, cadena=False):
    """«qemu-img info --output=json» ya leído (un diccionario o, con cadena, una
    lista), o None si falla; si no contesta a tiempo, error 38. forzar: con -U (force-share), para poder leer la
    imagen aunque una máquina en ejecución la tenga abierta."""
    orden = ["qemu-img", "info"] + (["-U"] if forzar else [])
    orden += (["--backing-chain"] if cadena else []) + ["--output=json", ruta]
    codigo, salida, _ = qemu_img_info(orden, ruta)
    if codigo != 0:
        return None
    try:
        return json.loads(salida)
    except ValueError:
        return None


def campo_json(datos, campo):
    """jq -r '.CAMPO // empty': el valor como texto, o "" si falta, es null o false."""
    if not isinstance(datos, dict):
        return ""
    valor = datos.get(campo)
    if valor is None or valor is False:
        return ""
    return str(valor)


def tam_a_bytes(tam):
    """40G, 512M o 1T → bytes."""
    return int(tam[:-1], 10) * {"M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}[tam[-1]]


def bytes_a_gib(n):
    """Bytes → GiB, redondeando hacia arriba."""
    return (n + 1073741823) // 1073741824


def tam_virtual(ruta):
    """Tamaño virtual de una imagen en bytes (como texto), o "" si no se puede leer."""
    return campo_json(qemu_info(ruta), "virtual-size")


def formato_de(ruta, forzar=True):
    return campo_json(qemu_info(ruta, forzar), "format")


def leer_respaldo(ruta):
    """Imagen base de un fichero (ruta completa), "" si no tiene o None si no se
    ha podido leer. Las rutas relativas son relativas al directorio del propio
    fichero, como las interpreta qemu."""
    info = qemu_info(ruta)
    if info is None:
        return None
    b = campo_json(info, "backing-filename")
    if b and not b.startswith("/"):
        b = os.path.dirname(ruta) + "/" + b
    return b


# --- La imagen de partida en el silo -----------------------------------------------

def imagen_protegida(o, ruta):
    """¿Es una de las imágenes cloud que descarga el script? Nunca se borran."""
    return ruta in (o.silo + "/" + IMAGEN_NOBLE, o.silo + "/" + IMAGEN_DEBIAN)


def imagen_compartida(o):
    """Copia de la imagen cloud en el directorio compartido de los profesores, si
    la han dejado allí (evita que cada alumno descargue cientos de MB), o ""."""
    ruta = o.dir_compartido + "/" + os.path.basename(o.base_img)
    return ruta if os.access(ruta, os.R_OK) else ""


def origen_disco_principal(o, imagen):
    """Cómo se hace el disco principal a partir de una imagen, para los mensajes."""
    if os.path.dirname(imagen) == o.silo:
        return "copia COW de %s" % os.path.basename(imagen)
    return "copia completa de %s" % imagen


def discos_extra(o, host, unidades):
    """Rutas de los discos extra de una máquina."""
    return ["%s/%s%s-%s.qcow2" % (o.silo, o.prefijo_fichero, host, u) for u in unidades]


def deducir_imagen_de_base(o):
    """Con --base: comprueba que la cadena de respaldo está completa y, si no se
    ha dicho con --imagen, deduce de qué imagen sale el fichero por el nombre de
    la última de la cadena:
      *debian*                     Debian 12
      noble*, *cloudimg*           Ubuntu 24.04 (imagen cloud)
      *ubuntu-base*, *gluster*     ubuntu-base (la base GlusterFS del boletín es
                                   una copia completa suya)
    Si no se reconoce, se trata como imagen cloud de Ubuntu y se avisa: así
    'administrador' siempre tiene sudo."""
    cadena = qemu_info(o.base_img, cadena=True)
    if cadena is None:
        fallar(39, "No se puede leer la imagen %s ni la cadena de imágenes de la que es copia.\n"
                   "Lo más probable es que falte (o se haya movido) la imagen de la que se hizo "
                   "la copia; compruébelo con:\n"
                   "  qemu-img info --backing-chain %s" % (o.base_img, o.base_img))
    if o.imagen_opt:
        return
    ultima = cadena[-1] if isinstance(cadena, list) and cadena else cadena
    raiz = os.path.basename(campo_json(ultima, "filename") or o.base_img)
    # ${raiz,,} con LC_ALL=C: solo las letras ASCII
    nombre = "".join(c.lower() if "A" <= c <= "Z" else c for c in raiz)
    if "debian" in nombre:
        o.imagen = "debian12"
    elif nombre.startswith("noble") or "cloudimg" in nombre:
        o.imagen = "noble"
    elif "ubuntu-base" in nombre or "gluster" in nombre:
        o.imagen = "ubuntu-base"
    else:
        o.imagen = "noble"
        base = os.path.basename(o.base_img)
        print("AVISO: no sé de qué imagen sale %s (no es copia de ninguna imagen conocida)." % base,
              file=sys.stderr)
        print("       Se trata como imagen cloud de Ubuntu 24.04 ('administrador' con sudo sin "
              "contraseña).", file=sys.stderr)
        print("       Si sale de ubuntu-base o de Debian, indíquelo: --imagen ubuntu-base, o "
              "--imagen debian12.", file=sys.stderr)
    o.os_variant = variante_de_imagen(o.imagen)


def comprobar_base_no_objetivo(o):
    """La imagen de partida no puede ser uno de los discos que se van a crear
    (con --limpiar se borraría antes de usarla)."""
    for f in o.obj_ficheros:
        if f == o.base_img:
            if o.base_opt:
                fallar(10, "La imagen indicada con --base (%s) es uno de los discos que se "
                           "crearían.\nElija otra imagen o cambie el nombre de la máquina."
                       % os.path.basename(o.base_img))
            fallar(10, "El disco que se crearía se llama %s, que es la imagen de la que\n"
                       "salen todas las máquinas. Póngale otro nombre a la máquina (p.ej. server1)."
                   % os.path.basename(o.base_img))
        if imagen_protegida(o, f):
            fallar(10, "El disco que se crearía se llama %s, que es una de las imágenes cloud de\n"
                       "las que salen las máquinas. Póngale otro nombre a la máquina (p.ej. "
                       "server1)." % os.path.basename(f))


def comprobar_tam_disco(o):
    """--tam no puede ser menor que la imagen de la que se hace la copia: qemu-img
    lo admite, pero la máquina arrancaría con el sistema de ficheros truncado."""
    if not os.path.isfile(o.base_img):
        return
    vs = tam_virtual(o.base_img)
    if re.fullmatch(r"[0-9]+", vs) is None:
        return
    vs = int(vs)
    if tam_a_bytes(o.tam_disco) < vs:
        # Sin --tam, el disco toma el tamaño de la imagen (ubuntu-base tiene 64G)
        if not o.tam_explicito:
            o.tam_disco = "%dG" % bytes_a_gib(vs)
            return
        fallar(15, "El tamaño --tam %s es menor que el de la imagen %s (%d GiB):\n"
                   "la copia quedaría truncada y la máquina no arrancaría bien. Indique un tamaño "
                   "igual o mayor." % (o.tam_disco, os.path.basename(o.base_img), bytes_a_gib(vs)))


def comprobar_imagen_base(o):
    """La imagen de partida: con --base, que exista y sirva; ubuntu-base, que
    esté; las imágenes cloud, que estén (si no, se descargan) y sean qcow2."""
    if o.base_opt:
        if not os.path.isfile(o.base_img):
            fallar(39, "La imagen indicada con --base no está en el silo: %s\n"
                       "Mire qué imágenes tiene con: ls %s/*.qcow2" % (o.base_img, o.silo))
        formato = formato_de(o.base_img)
        if formato != "qcow2":
            fallar(39, "La imagen indicada con --base no es un qcow2 válido: %s (formato: %s).\n"
                       "Mire qué imágenes tiene con: ls %s/*.qcow2"
                   % (o.base_img, formato or "desconocido", o.silo))
        # Una imagen base no puede ser el disco de ninguna máquina, ni siquiera
        # apagada: en cuanto arrancara, escribiría en ella y las copias que
        # dependen de ella quedarían corruptas
        cargar_dominios_vecinos(o)
        otro = o.disco_usado_por.get(o.base_img)
        if otro and otro.startswith(o.prefijo_dominio + "-") and es_base_a_medias(o, otro):
            fallar(39, "La imagen %s no llegó a quedar lista: es el disco de la máquina '%s', en "
                       "la que\nno se ha completado la instalación de GlusterFS. Vuelva a "
                       "construirla y después repita la orden:\n  %s %s--limpiar --glusterfs %s"
                   % (o.base_img, otro, orden_provision(), prefijo_en_orden(o),
                      otro[len(o.prefijo_dominio) + 1:]))
        if otro:
            fallar(39, "La imagen %s es el disco de la máquina '%s' (aunque esté apagada).\n"
                       "Si la usa como imagen base, al arrancar '%s' las copias se "
                       "corromperían.\n"
                       "Elimine antes esa máquina, o haga una copia completa del disco y use la "
                       "copia:\n  cp %s %s/mi-base.qcow2" % (o.base_img, otro, otro, o.base_img,
                                                            o.silo))
        # Sin -U, qemu-img se niega si otro proceso (p.ej. una máquina de otro
        # usuario) tiene la imagen abierta para escribir
        if qemu_info(o.base_img, forzar=False) is None:
            _, salida, errores = qemu_img_info(["qemu-img", "info", o.base_img], o.base_img)
            if "lock" in (salida + errores).lower():
                fallar(39, "La imagen %s la tiene abierta para escribir una máquina en "
                           "ejecución.\nApáguela (o elimine su dominio) antes de usarla como "
                           "imagen base: las copias de un disco\nque se está escribiendo "
                           "quedarían corruptas." % o.base_img)
        deducir_imagen_de_base(o)
        return

    # ubuntu-base: la dejan los profesores en el servidor; no se descarga
    if o.imagen == "ubuntu-base":
        if not os.access(o.base_img, os.R_OK) or formato_de(o.base_img) != "qcow2":
            fallar(39, "No encuentro la imagen ubuntu-base del boletín 1 en %s\n"
                       "(o no se puede leer, o no es un qcow2). En los servidores de la "
                       "asignatura está ahí.\n"
                       "Si no la tiene, construya la base a partir de una imagen cloud: "
                       "--imagen noble" % o.base_img)
        return

    if not os.path.isfile(o.base_img):
        if o.dry_run:
            # Se avisa dentro del plan, no aquí, para que salga en orden
            o.base_img_falta = True
            return
        descargar_imagen_base(o)
        recien_descargada = True
    else:
        recien_descargada = False

    # -U (force-share) por si alguna máquina en ejecución tiene abierta la
    # imagen; sin él, qemu-img se niega por el bloqueo de escritura
    formato = formato_de(o.base_img)
    if formato != "qcow2":
        if recien_descargada:
            borrar_si_existe(o.base_img)
            fallar(37, "Lo descargado no es un qcow2 válido (formato: %s); se ha eliminado.\n"
                       "Puede que la red del servidor esté redirigiendo la descarga. Descárguela "
                       "usted:\n  wget %s -O %s" % (formato or "desconocido", o.base_img_url,
                                                o.base_img))
        fallar(37, "La imagen base '%s' no es un qcow2 válido (formato: %s).\n"
                   "Probablemente la descarga falló. Bórrela y vuelva a ejecutar el script, que "
                   "la descargará:\n  rm %s" % (o.base_img, formato or "desconocido", o.base_img))
    if not recien_descargada:
        comprobar_imagen_sin_usar(o)


def tam_publicado(imagen):
    """Tamaño virtual de la imagen cloud tal como se descarga, o None si no se
    comprueba (solo el de noble está en el manual)."""
    return TAM_IMAGEN_BASE if imagen == "noble" else None


def gib(n):
    """Bytes → «3,5» o «40» (GiB), para los mensajes."""
    return ("%.1f" % (n / 1024 ** 3)).rstrip("0").rstrip(".").replace(".", ",")


def por_que_esta_usada(o, info):
    """Lo que indica que la imagen cloud del silo ya no es la descargada: una
    lista de motivos, vacía si parece la original."""
    motivos = []
    instantaneas = [s.get("name", "?") for s in (info.get("snapshots") or [])
                    if isinstance(s, dict)]
    if instantaneas:
        motivos.append("tiene instantáneas (%s)" % ", ".join(instantaneas))
    if info.get("backing-filename"):
        motivos.append("depende de otra imagen (%s)" % info["backing-filename"])
    # Solo si la han agrandado mucho (qemu-img resize, para usarla como disco):
    # la que se descarga puede cambiar de tamaño de una compilación a otra, y
    # entonces todas las del silo serían «usadas» y la descarga no lo arreglaría
    publicado, virtual = tam_publicado(o.imagen), info.get("virtual-size")
    if publicado and isinstance(virtual, int) and virtual > 2 * publicado:
        motivos.append("la han agrandado: mide %s GiB, y la que se descarga, unos %s GiB"
                       % (gib(virtual), gib(publicado)))
    return motivos


def maquina_con_la_imagen(o):
    """La máquina del alumno (también las que esta orden va a rehacer) que usa la
    imagen como disco, o None. Solo las suyas: mirar las de todo el servidor
    costaría una orden de virsh por máquina. Si una encendida de otro nombre la
    tiene abierta, la detecta el bloqueo de qemu-img."""
    imagen = os.path.realpath(o.base_img)
    prefijos = tuple(sorted({o.usuario + "-", o.prefijo_dominio + "-"}))
    for d in dominios_del_servidor():
        if d.startswith(prefijos) and any(os.path.realpath(f) == imagen
                                          for f in discos_persistentes(d)):
            return d
    return None


def comprobar_imagen_sin_usar(o):
    """Error 36 si la imagen cloud del silo ya se ha usado como disco de una
    máquina: cloud-init no llegaría a terminar sobre un sistema ya configurado,
    y la espera se agotaría una y otra vez. No se toca la imagen: es del alumno."""
    nombre = os.path.basename(o.base_img)
    maquina = maquina_con_la_imagen(o)
    if maquina is None and qemu_info(o.base_img, forzar=False) is None:
        _, salida, errores = qemu_img_info(["qemu-img", "info", o.base_img], o.base_img)
        if "lock" in (salida + errores).lower():
            maquina = ""
    if maquina is not None:
        quien = ("la máquina '%s' (aunque esté apagada)" % maquina if maquina else
                 "una máquina encendida, que la tiene abierta")
        fallar(36, "La imagen %s es el disco de %s, así que ya no es\n"
                   "la que se descargó: sobre ella, cloud-init no llegaría a terminar en las máquinas\n"
                   "nuevas, y si la renombra esa máquina no arrancará. Elimine antes esa máquina,\n"
                   "aparte la imagen y repita la orden, o avise a su profesor." % (nombre, quien))
    info = qemu_info(o.base_img)
    motivos = por_que_esta_usada(o, info) if isinstance(info, dict) else []
    if motivos:
        apartada = "%s-usada.img" % os.path.splitext(o.base_img)[0]
        fallar(36, "La imagen %s del silo ya se ha usado como disco de una máquina: %s.\n"
                   "Sobre ella, cloud-init no llegaría a terminar en las máquinas nuevas. Apártela con\n"
                   "otro nombre, sin borrarla, y vuelva a ejecutar la orden: se descargará una limpia.\n"
                   "  mv %s %s" % (nombre, "; ".join(motivos), o.base_img, apartada))


# --- Descarga de la imagen de partida -------------------------------------------------

def descargar(o, url, fichero, silencioso=False):
    """Descarga URL en FICHERO con wget o, si no hay, con curl. Devuelve el código."""
    if shutil.which("wget"):
        orden = ["wget", "-q"] + ([] if silencioso else ["--show-progress"]) + ["-O", fichero, url]
    elif shutil.which("curl"):
        orden = ["curl"] + (["-fsSL"] if silencioso else ["-fL", "--progress-bar"]) \
            + ["-o", fichero, url]
    else:
        fallar(38, "No hay ni wget ni curl para descargar la imagen base.\n"
                   "Descárguela usted en el silo con el nombre %s." % os.path.basename(o.base_img))
    return ejecutar_visible(orden)


def suma_de(fichero, bits):
    h = hashlib.sha256() if bits == 256 else hashlib.sha512()
    with open(fichero, "rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


def verificar_suma(o, fichero):
    """Compara lo descargado con la suma que se publica junto a la imagen. Si no
    se puede obtener la suma se avisa y se sigue: la imagen se comprueba
    igualmente con qemu-img."""
    if not o.base_img_sumas:
        return
    sumas = fichero + ".sumas"
    nombre = os.path.basename(o.base_img_url)
    bits = 512 if o.base_img_sumas.endswith("SHA512SUMS") else 256
    if descargar(o, o.base_img_sumas, sumas, silencioso=True) != 0:
        borrar_si_existe(sumas)
        print("AVISO: no se ha podido descargar %s para comprobar la imagen." % o.base_img_sumas,
              file=sys.stderr)
        return
    esperadas = []
    for linea in (leer_bytes(sumas) or b"").decode("utf-8", "replace").split("\n"):
        campos = linea.split()
        if len(campos) >= 2 and (campos[1][1:] if campos[1].startswith("*") else campos[1]) == nombre:
            esperadas.append(campos[0])
    borrar_si_existe(sumas)
    esperada = "\n".join(esperadas)
    if not esperada:
        print("AVISO: no se ha podido comprobar la suma SHA-%d de la imagen." % bits,
              file=sys.stderr)
        return
    if esperada != suma_de(fichero, bits):
        borrar_si_existe(fichero)
        quitar_disco_creado(o, fichero)
        fallar(37, "Lo descargado no coincide con la suma publicada (%s): la descarga está\n"
                   "incompleta o alterada, y se ha eliminado. Vuelva a ejecutar el script para "
                   "repetirla." % o.base_img_sumas)
    print("✔ Suma SHA-%d comprobada." % bits)


def descargar_imagen_base(o):
    """Copia la imagen del directorio compartido o la descarga. Con un nombre
    temporal propio de esta ejecución: dos ejecuciones a la vez no se pisan, y
    una descarga a medias nunca se confunde con la imagen (solo se renombra, de
    golpe, si termina bien)."""
    tmp = "%s%s%d" % (o.base_img, DESCARGANDO, os.getpid())
    tam = "unos 430 MB" if o.imagen == "debian12" else "unos 600 MB"
    borrar_si_existe(tmp)
    o.discos_creados.append(tmp)

    compartida = imagen_compartida(o)
    if compartida:
        print("→ No está %s en el silo. Se copia de %s…" % (os.path.basename(o.base_img),
                                                           compartida))
        codigo = ejecutar_visible(["cp", compartida, tmp])
        if codigo != 0:
            borrar_si_existe(tmp)
            quitar_disco_creado(o, tmp)
            fallar(37, "No se ha podido copiar %s (código %d)." % (compartida, codigo))
    else:
        print("→ No está %s en el silo. Se descarga de:" % os.path.basename(o.base_img))
        print("  %s  (%s; puede tardar un rato)" % (o.base_img_url, tam))
        codigo = descargar(o, o.base_img_url, tmp)
        if codigo != 0:
            borrar_si_existe(tmp)
            quitar_disco_creado(o, tmp)
            fallar(37, "No se ha podido descargar la imagen base (código %d).\n"
                       "Compruebe la conexión, o descárguela usted:\n  wget %s -O %s"
                   % (codigo, o.base_img_url, o.base_img))
        verificar_suma(o, tmp)

    # 0644, sea cual sea la umask: con la máquina encendida, libvirt le pone el
    # grupo kvm (el de todos los alumnos) y, con la umask 002 (0664), cualquiera
    # podría escribir en la imagen de la que dependen todas sus máquinas
    os.chmod(tmp, 0o644)
    os.replace(tmp, o.base_img)
    quitar_disco_creado(o, tmp)
    registrar("creada la imagen %s" % o.base_img)
    print("✔ Imagen base lista: %s" % o.base_img)


# --- Discos ---------------------------------------------------------------------------
#
# Todos los discos los crea el script; los registra en o.discos_creados antes de
# crearlos, para que se eliminen si la ejecución falla a medias.

# Lo que lleva esto en el nombre es un temporal de la descarga de la imagen
# base (ella y su suma): no es del alumno, y no va al registro
DESCARGANDO = ".descargando."


def borrar_si_existe(ruta):
    """rm -f RUTA."""
    try:
        os.remove(ruta)
    except FileNotFoundError:
        return
    if DESCARGANDO not in os.path.basename(ruta):
        registrar("eliminado %s" % ruta)


def quitar_disco_creado(o, ruta):
    """Quita un fichero del registro de creados (cuando pasa a ser definitivo)."""
    o.discos_creados = [d for d in o.discos_creados if d != ruta]


def qemu_img_crear(argumentos, cwd=None):
    """qemu-img con la salida a /dev/null y los errores a la vista; si falla,
    la ejecución termina de forma inesperada con su código, como con set -e."""
    codigo = ejecutar_visible(["qemu-img"] + argumentos, cwd=cwd, salida=False)
    if codigo != 0:
        raise FalloInesperado(codigo)


def anotar_disco_nuevo(o, ruta):
    """Anota un disco que se va a crear, para la marcha atrás. Si ya existe, lo
    ha creado otra orden mientras se ejecutaba esta (los conflictos se
    comprueban al empezar): no se sobrescribe ni se anota."""
    if os.path.lexists(ruta):
        fallar(21, "El disco %s ya existe: lo ha creado otra orden mientras se ejecutaba "
                   "esta.\nNo se ha tocado. Compruébelo con: %s --listar" % (ruta, orden_provision()))
    o.discos_creados.append(ruta)


def crear_disco_cow(o, ruta, base, tam):
    """Copia COW de una imagen que está en el mismo directorio del silo. El
    respaldo se referencia con ruta relativa, como hace el manual, para que el
    silo se pueda mover sin romper la cadena."""
    anotar_disco_nuevo(o, ruta)
    qemu_img_crear(["create", "-f", "qcow2", "-b", os.path.basename(base), "-F", "qcow2",
                    os.path.basename(ruta), tam], cwd=os.path.dirname(ruta))
    registrar("creado el disco %s" % ruta)


def crear_disco_copia(o, ruta, origen, tam):
    """Copia completa de una imagen de fuera del silo (ubuntu-base, que está en
    un directorio compartido): una copia COW dependería de un fichero que no es
    del alumno y que puede cambiar. Si se pide un tamaño mayor, se amplía."""
    anotar_disco_nuevo(o, ruta)
    codigo = ejecutar_visible(["cp", origen, ruta])
    if codigo != 0:
        raise FalloInesperado(codigo)
    # cp conserva el modo del original (ubuntu-base es 664): el disco, en 0644
    # como los que crea qemu-img, que no puede escribir el grupo kvm cuando
    # libvirt se lo asigna con la máquina encendida
    os.chmod(ruta, 0o644)
    vs = tam_virtual(ruta)
    if re.fullmatch(r"[0-9]+", vs) and tam_a_bytes(tam) > int(vs):
        qemu_img_crear(["resize", "-q", ruta, tam])
    registrar("creado el disco %s" % ruta)


def crear_disco_principal(o, ruta, imagen, tam):
    """Copia COW de una imagen del silo, o copia completa si la imagen está
    fuera de él (ubuntu-base)."""
    if os.path.dirname(imagen) == o.silo:
        crear_disco_cow(o, ruta, imagen, tam)
    else:
        crear_disco_copia(o, ruta, imagen, tam)


def crear_disco_vacio(o, ruta, tam):
    anotar_disco_nuevo(o, ruta)
    qemu_img_crear(["create", "-f", "qcow2", ruta, tam])
    registrar("creado el disco %s" % ruta)
