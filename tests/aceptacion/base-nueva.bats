#!/usr/bin/env bats
# Tests de aceptación de ssoo-us (no se importan de ci-provision): con --limpiar
# o --examen-glusterfs, la imagen base GlusterFS nueva se construye antes de
# eliminar lo anterior. Qué se elimina al empezar, qué se comprueba otra vez con
# la base lista y qué queda si algo falla. Con el entorno de ci-provision.bats y
# el virsh de mocks-ssoo-us.

setup() {
    load 'helpers'
    load 'bats/bats-support/load'
    load 'bats/bats-assert/load'
    preparar_entorno
    export PATH="$ACEPTACION_DIR/mocks-ssoo-us:$PATH"
    BASE="${USUARIO}-gluster-base"
}

provision() { bash "$SCRIPT" "$@" </dev/null; }

# La base no llega a estar lista (error 70)
no_termina() {
    CI_PROVISION_WAIT_TIMEOUT=3 MOCK_CI_RUNNING=100000 provision "$@"
}

# mientras ACCION OPCIONES...: provision OPCIONES, parado al ir a eliminar la
# definición de la máquina de la base; entonces se ejecuta ACCION en el silo,
# como el alumno en otra terminal, y sigue
mientras() {
    local accion="$1" paso="$BATS_TEST_TMPDIR/paso" pid n
    shift
    rm -f "$paso" "$paso.llegado" "$MOCK_STATE/espera-hecha"
    MOCK_ESPERA="undefine:$paso" MOCK_ESPERA_DE="$BASE" provision "$@" &
    pid=$!
    for (( n = 0; n < 300; n++ )); do
        [[ -e "$paso.llegado" ]] && break
        sleep 0.1
    done
    [[ -e "$paso.llegado" ]] || echo "NO HA LLEGADO A LA ESPERA"
    ( cd "$SILO" && eval "$accion" ) >/dev/null
    touch "$paso"
    wait "$pid"
}

copia_de() { qemu-img info --output=json "$1" | jq -r '."backing-filename"'; }

# Los nodos de antes, enteros y sobre la imagen base BASE
nodos_siguen_sobre() {
    local n
    [ -e "$SILO/$1" ] || return 1
    for n in server1 server2 server3 server4; do
        dominio_existe "${USUARIO}-$n" || return 1
        [ "$(copia_de "$SILO/$n.qcow2")" = "$1" ] || return 1
        [ -e "$SILO/$n-vdb.qcow2" ] || return 1
    done
}

# Nodos hechos con la base que se quedó con su nombre provisional
nodos_sobre_la_provisional() {
    provision --gluster-cluster
    MOCK_FALLA=undefine MOCK_FALLA_DE="${USUARIO}-server1" provision --si --limpiar --gluster-cluster || true
    provision --si --limpiar --gluster-cluster --base gluster-base.nueva.qcow2
}

@test "ssoo-us --limpiar con nodos que son copia de la base provisional: error 21, no elimina nada y dice cómo seguir" {
    run nodos_sobre_la_provisional
    assert_success
    local orden
    for orden in "--limpiar --gluster-cluster" "--examen-glusterfs"; do
        # shellcheck disable=SC2086
        run no_termina --si $orden
        assert_failure 21
        assert_output --partial "gluster-base.nueva.qcow2: es la imagen base de server"
        assert_output --partial "--eliminar MAQUINA"
        refute_output --partial "eliminado"
        nodos_siguen_sobre gluster-base.nueva.qcow2
    done
    # Lo que dice el mensaje funciona
    run provision --si --eliminar server1 server2 server3 server4
    assert_success
    run provision --si --limpiar --gluster-cluster
    assert_success
    nodos_siguen_sobre gluster-base.qcow2
    [ ! -e "$SILO/gluster-base.nueva.qcow2" ]
}

@test "ssoo-us --limpiar con una base provisional y el disco de un nodo ilegible: error 21 y no elimina nada" {
    run provision --gluster-cluster --no-wait
    assert_success
    qemu-img create -f qcow2 "$SILO/gluster-base.nueva.qcow2" 1G >/dev/null
    printf 'QFI\373roto' > "$SILO/server2.qcow2"
    run provision --si --limpiar --gluster-cluster --no-wait
    assert_failure 21
    assert_output --partial "server2.qcow2"
    refute_output --partial "eliminado"
    [ -e "$SILO/gluster-base.nueva.qcow2" ]
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us --limpiar tras un error 71: el disco de la base a medias se elimina al empezar, con su máquina" {
    MOCK_CI_RESULT_DE="$BASE:error" run provision --gluster-cluster
    assert_failure 71
    # Mientras la máquina siga ahí, no se propone reutilizar su disco
    run provision --gluster-cluster
    assert_failure 21
    refute_output --partial "Reutilizar la imagen base"
    run no_termina --si --limpiar --gluster-cluster
    assert_failure 70
    assert_output --partial "    disco $SILO/gluster-base.qcow2"
    refute_output --partial "no se recupera"
    [ ! -e "$SILO/gluster-base.qcow2" ]
    [ ! -e "$SILO/gluster-base.nueva.qcow2" ]
}

@test "ssoo-us --limpiar con la máquina de la base definida y nodos copia de su disco: lo conserva hasta tener la nueva" {
    run provision --gluster-cluster
    assert_success
    definir_dominio "$BASE" "shut off" "$SILO/gluster-base.qcow2"
    run no_termina --si --limpiar --gluster-cluster
    assert_failure 70
    nodos_siguen_sobre gluster-base.qcow2
}

@test "ssoo-us --limpiar y se hace una copia de la base anterior mientras se construye la nueva: error 21, conserva todo" {
    run provision --gluster-cluster
    assert_success
    run mientras 'qemu-img create -f qcow2 -b gluster-base.qcow2 -F qcow2 otra.qcow2' \
        --si --limpiar --gluster-cluster
    assert_failure 21
    assert_output --partial "gluster-base.qcow2: es la imagen base de otra.qcow2, que se conserva"
    refute_output --partial "server1 eliminado"
    assert_output --partial "la imagen base gluster-base.nueva.qcow2 ya estaba terminada y se conserva"
    nodos_siguen_sobre gluster-base.qcow2
    [ -e "$SILO/gluster-base.nueva.qcow2" ]
}

@test "ssoo-us --examen-glusterfs y otra máquina pasa a usar un disco mientras se construye la base: error 21, conserva todo" {
    run provision --gluster-cluster
    assert_success
    run mientras 'definir_dominio otra running "$SILO/server3-vdb.qcow2"' --si --examen-glusterfs
    assert_failure 21
    assert_output --partial "server3-vdb.qcow2: lo usa la máquina 'otra'"
    refute_output --partial "server1 eliminado"
    nodos_siguen_sobre gluster-base.qcow2
}

@test "ssoo-us --limpiar y un nodo pasa a tener sus discos fuera del silo mientras se construye la base: error 21, conserva todo" {
    run provision --gluster-cluster
    assert_success
    run mientras 'definir_dominio "${USUARIO}-server4" running /otro/disco.qcow2' \
        --si --limpiar --gluster-cluster
    assert_failure 21
    assert_output --partial "${USUARIO}-server4: sus discos ya no están en su silo"
    refute_output --partial "server1 eliminado"
    nodos_siguen_sobre gluster-base.qcow2
}

@test "ssoo-us --limpiar y se elimina un nodo en otra terminal mientras se construye la base: sigue y lo crea todo" {
    run provision --gluster-cluster
    assert_success
    run mientras 'rm -rf "$MOCK_STATE/dominios/${USUARIO}-server2" server2.qcow2 server2-vd?.qcow2' \
        --si --limpiar --gluster-cluster
    assert_success
    refute_output --partial "server2 eliminado"
    refute_output --partial "server2.qcow2 eliminado"
    assert_output --partial "server1 eliminado"
    nodos_siguen_sobre gluster-base.qcow2
    [ ! -e "$SILO/gluster-base.nueva.qcow2" ]
}

@test "ssoo-us --limpiar y la base anterior desaparece antes de construir la nueva: la nueva no se pierde" {
    run provision --gluster-cluster
    assert_success
    # Queda la máquina de una base a medias, que se elimina al empezar
    MOCK_CI_RESULT_DE="$BASE:error" run provision --si --limpiar --gluster-cluster
    assert_failure 71
    run mientras 'rm -f gluster-base.qcow2' --si --limpiar --gluster-cluster
    assert_success
    nodos_siguen_sobre gluster-base.qcow2
    [ ! -e "$SILO/gluster-base.nueva.qcow2" ]
}

@test "ssoo-us --limpiar y no puede eliminar lo anterior: no propone la base provisional para --base" {
    run provision --gluster-cluster
    assert_success
    MOCK_FALLA=undefine MOCK_FALLA_DE="${USUARIO}-server1" run provision --si --limpiar --gluster-cluster
    assert_failure 21
    assert_output --partial "la imagen base gluster-base.nueva.qcow2 ya estaba terminada y se conserva"
    assert_output --partial "al repetir la orden con --limpiar se elimina y se vuelve a construir"
    refute_output --partial "--base gluster-base.nueva.qcow2"
}

@test "ssoo-us --limpiar --glusterfs con el nombre de una máquina normal y la base no termina: conserva su disco" {
    run provision --no-wait server1
    assert_success
    local antes
    antes="$(cksum < "$SILO/server1.qcow2")"
    run no_termina --si --limpiar --glusterfs server1
    assert_failure 70
    assert_output --partial "    dominio ${USUARIO}-server1"
    assert_output --partial "Lo demás que existía antes sigue como estaba."
    [ "$(cksum < "$SILO/server1.qcow2")" = "$antes" ]
}

@test "ssoo-us --limpiar con una base buena y la siguiente con error 71: conserva la buena y propone usarla" {
    run provision --glusterfs gluster-base
    assert_success
    local antes
    antes="$(cksum < "$SILO/gluster-base.qcow2")"
    MOCK_CI_RESULT_DE="$BASE:error" run provision --si --limpiar --gluster-cluster
    assert_failure 71
    run provision --gluster-cluster
    assert_failure 21
    assert_output --partial "c) Reutilizar la imagen base"
    run no_termina --si --limpiar --gluster-cluster
    assert_failure 70
    [ "$(cksum < "$SILO/gluster-base.qcow2")" = "$antes" ]
    [ ! -e "$SILO/gluster-base.nueva.qcow2" ]
}

@test "ssoo-us --limpiar tras un error 71 con el disco de un nodo ilegible: error 21 y no elimina nada" {
    MOCK_CI_RESULT_DE="$BASE:error" run provision --gluster-cluster
    assert_failure 71
    printf 'QFI\373roto' > "$SILO/server2.qcow2"
    run no_termina --si --limpiar --gluster-cluster
    assert_failure 21
    assert_output --partial "server2.qcow2"
    dominio_existe "$BASE"
    [ -e "$SILO/gluster-base.qcow2" ]
}

@test "ssoo-us --limpiar con un nodo que usa la base provisional como disco: error 21 y no elimina nada" {
    qemu-img create -f qcow2 "$SILO/gluster-base.nueva.qcow2" 1G >/dev/null
    definir_dominio "${USUARIO}-server1" "shut off" "$SILO/gluster-base.nueva.qcow2"
    run no_termina --si --limpiar --gluster-cluster
    assert_failure 21
    assert_output --partial "gluster-base.nueva.qcow2: lo usa la máquina '${USUARIO}-server1'"
    [ -e "$SILO/gluster-base.nueva.qcow2" ]
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us --base con la base que terminó con errores: error 39, y propone volver a construirla" {
    MOCK_CI_RESULT_DE="$BASE:error" run provision --gluster-cluster
    assert_failure 71
    run provision --gluster-cluster --base gluster-base.qcow2
    assert_failure 39
    assert_output --partial "no llegó a quedar lista"
    assert_output --partial "--limpiar --glusterfs gluster-base"
    refute_output --partial "cp $SILO"
    # Lo que dice el mensaje funciona
    run provision --si --limpiar --glusterfs gluster-base
    assert_success
    run provision --gluster-cluster --base gluster-base.qcow2
    assert_success
}

@test "ssoo-us --limpiar con otra máquina que es copia de la base provisional: error 21 y dice cómo eliminarla" {
    qemu-img create -f qcow2 "$SILO/gluster-base.nueva.qcow2" 1G >/dev/null
    qemu-img create -f qcow2 -b gluster-base.nueva.qcow2 -F qcow2 "$SILO/server5.qcow2" >/dev/null
    definir_dominio "${USUARIO}-server5" "shut off" "$SILO/server5.qcow2"
    run provision --si --limpiar --gluster-cluster
    assert_failure 21
    assert_output --partial "gluster-base.nueva.qcow2: es la imagen base de server5.qcow2"
    assert_output --partial "--eliminar MAQUINA"
    refute_output --partial "Elija otro nombre"
}

@test "ssoo-us --limpiar tras un error 71 y otra máquina hecha a mano con el nombre de la base: conserva su disco" {
    MOCK_CI_RESULT_DE="$BASE:error" run provision --gluster-cluster
    assert_failure 71
    [ -e "$SILO/cloudinit-$BASE/base-en-construccion" ]
    # Mismo nombre y mismo disco, pero otra máquina: otro UUID
    echo "0123456789abcdef0123456789abcdef" > "$MOCK_STATE/dominios/$BASE/uuid"
    run no_termina --si --limpiar --gluster-cluster
    assert_failure 70
    [ -e "$SILO/gluster-base.qcow2" ]
}

@test "ssoo-us --glusterfs que termina bien no deja la marca de base en construcción" {
    run provision --glusterfs gluster-base
    assert_success
    [ -d "$SILO/cloudinit-$BASE" ]
    [ ! -e "$SILO/cloudinit-$BASE/base-en-construccion" ]
}
