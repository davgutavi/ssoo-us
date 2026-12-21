#!/usr/bin/env bats
# Tests de aceptación de ssoo-us (no se importan de ci-provision): dos
# ejecuciones a la vez del mismo alumno no se pisan. Lo que crea o elimina toma
# un bloqueo del silo hasta que la creación está completa; y lo que aparece
# mientras tanto (creado por otra orden) no se sobrescribe ni se deshace. Con el
# entorno de ci-provision.bats y los simuladores de mocks-ssoo-us (MOCK_ESPERA
# para una ejecución en una orden hasta que el test la suelta). Al final, varios
# alumnos creando a la vez: el reintento de virt-install cuando libvirt está
# ocupado con otra creación (MOCK_VIRT_INSTALL_CHOCA).

setup() {
    load 'helpers'
    load 'bats/bats-support/load'
    load 'bats/bats-assert/load'
    preparar_entorno
    export PATH="$ACEPTACION_DIR/mocks-ssoo-us:$PATH"
    PARADA="$BATS_TEST_TMPDIR/sigue"
}

# lanzar_parada ORDEN ARGUMENTOS...: lanza provision en segundo plano, parado en
# la primera llamada a ORDEN, y espera a que llegue ahí
lanzar_parada() {
    local orden="$1" n
    shift
    MOCK_ESPERA="$orden:$PARADA" bash "$SCRIPT" "$@" > "$BATS_TEST_TMPDIR/primera" 2>&1 &
    PRIMERA=$!
    for (( n = 0; n < 200; n++ )); do
        [[ -e "$PARADA.llegado" ]] && return 0
        sleep 0.1
    done
    echo "La primera ejecución no ha llegado a $orden" >&2
    return 1
}

# soltar_primera: la deja seguir y espera a que termine; su código, en PRIMERA_ESTADO
soltar_primera() {
    touch "$PARADA"
    PRIMERA_ESTADO=0
    wait "$PRIMERA" || PRIMERA_ESTADO=$?
}

@test "ssoo-us dos ejecuciones a la vez: la segunda, aunque sea con --limpiar, no toca nada" {
    lanzar_parada virt-install server1
    run bash "$SCRIPT" --limpiar --si server1
    assert_failure 24
    assert_output --partial "Ya hay otra ejecución de"
    assert_output --partial "pgrep -u $USUARIO -af ssoo-us"
    refute_output --partial "Traceback"
    soltar_primera
    [ "$PRIMERA_ESTADO" -eq 0 ]
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
    [ "$(llamadas "destroy")" -eq 0 ]
}

@test "ssoo-us --examen-glusterfs mientras otra construye la base: error 24 y la primera termina" {
    lanzar_parada virt-install --gluster-cluster
    run bash "$SCRIPT" --examen-glusterfs --si </dev/null
    assert_failure 24
    refute_output --partial "Traceback"
    soltar_primera
    [ "$PRIMERA_ESTADO" -eq 0 ]
    dominio_existe "${USUARIO}-server4"
    [ "$(llamadas "destroy")" -eq 0 ]
}

@test "ssoo-us crea otra máquina mientras la primera espera a configurarse" {
    lanzar_parada qemu-agent-command server1
    run bash "$SCRIPT" server2
    assert_success
    dominio_existe "${USUARIO}-server2"
    soltar_primera
    [ "$PRIMERA_ESTADO" -eq 0 ]
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us relanzar con --limpiar durante la espera: la primera deja de ocuparse de la máquina" {
    lanzar_parada qemu-agent-command server1
    run bash "$SCRIPT" --limpiar --si server1
    assert_success
    soltar_primera
    # La de la primera ya no está: no consta que haya quedado configurada
    [ "$PRIMERA_ESTADO" -eq 72 ]
    run cat "$BATS_TEST_TMPDIR/primera"
    assert_output --partial "${USUARIO}-server1 ya no es la máquina que ha creado esta orden"
    assert_output --partial "  ${USUARIO}-server1: otra orden la ha eliminado y vuelto a crear con el mismo nombre"
    refute_output --partial "✔ ${USUARIO}-server1 operativa"
    refute_output --partial "Traceback"
    dominio_existe "${USUARIO}-server1"
    # Solo la segunda le quita el medio y la reinicia en frío
    [ "$(llamadas "virsh start ${USUARIO}-server1")" -eq 1 ]
    [ "$(llamadas "change-media ${USUARIO}-server1")" -eq 2 ]   # --live y --config, una vez
}

@test "ssoo-us crea otra máquina mientras los nodos del clúster esperan a configurarse" {
    # En la espera de los nodos, no en la de la base (que va con el bloqueo tomado)
    export MOCK_ESPERA_DE="${USUARIO}-server1"
    lanzar_parada qemu-agent-command --gluster-cluster
    unset MOCK_ESPERA_DE
    run bash "$SCRIPT" cliente1
    assert_success
    dominio_existe "${USUARIO}-cliente1"
    soltar_primera
    [ "$PRIMERA_ESTADO" -eq 0 ]
    dominio_existe "${USUARIO}-server4"
}

@test "ssoo-us si el dominio aparece justo antes de crearlo: error 21 y no lo elimina" {
    # El tercer dominfo es el de justo antes de virt-install (los dos primeros,
    # los de comprobar los conflictos)
    export MOCK_APARECE_EN_DOMINFO="${USUARIO}-server1:3"
    run bash "$SCRIPT" server1
    assert_failure 21
    assert_output --partial "La máquina '${USUARIO}-server1' ya existe: la ha creado otra orden"
    refute_output --partial "Traceback"
    [ "$(llamadas "virt-install")" -eq 0 ]
    [ "$(llamadas "destroy ${USUARIO}-server1")" -eq 0 ]
    [ "$(llamadas "undefine ${USUARIO}-server1")" -eq 0 ]
    dominio_existe "${USUARIO}-server1"
    # Lo que sí ha creado esta ejecución se deshace
    [ ! -e "$SILO/server1.qcow2" ]
}

@test "ssoo-us si otro define una máquina con el mismo nombre mientras se crea, el deshacer no la toca" {
    # virt-install falla sin crear nada y, antes de deshacer, aparece una máquina
    # con ese nombre y otro disco (la de otro alumno con el mismo --prefijo). El
    # cuarto dominfo es el del deshacer (dos de los conflictos y el de antes de
    # virt-install)
    export MOCK_VIRT_INSTALL_FALLA=1 MOCK_APARECE_EN_DOMINFO="${USUARIO}-server1:4"
    run bash "$SCRIPT" server1
    assert_failure
    refute_output --partial "Traceback"
    assert_output --partial "no lo ha creado esta ejecución"
    [ "$(llamadas "destroy ${USUARIO}-server1")" -eq 0 ]
    [ "$(llamadas "undefine ${USUARIO}-server1")" -eq 0 ]
    dominio_existe "${USUARIO}-server1"
    # Lo suyo sí se deshace
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server1" ]
}

# Varios alumnos creando máquinas a la vez: libvirt rechaza la creación si otra
# ocupa en ese momento el silo del sistema boot-scratch (MOCK_VIRT_INSTALL_CHOCA)

@test "ssoo-us si libvirt está creando otra máquina a la vez: lo reintenta y la crea" {
    MOCK_VIRT_INSTALL_CHOCA=2 CI_PROVISION_REINTENTO_SECS=0 run bash "$SCRIPT" server1
    assert_success
    assert_output --partial "se vuelve a intentar en 0 s (intento 2 de 5)"
    assert_output --partial "se vuelve a intentar en 0 s (intento 3 de 5)"
    refute_output --partial "asynchronous jobs running"
    refute_output --partial "Domain installation does not appear"
    [ "$(llamadas "(choque ")" -eq 2 ]
    dominio_existe "${USUARIO}-server1"
}

@test "ssoo-us si libvirt sigue ocupado en los 5 intentos: error 38 y lo deshace" {
    MOCK_VIRT_INSTALL_CHOCA=5 CI_PROVISION_REINTENTO_SECS=0 run bash "$SCRIPT" --extra-disks server1
    assert_failure 38
    assert_output --partial "en 5 intentos"
    assert_output --partial "Es pasajero: repita la orden."
    assert_output --partial "Deshaciendo lo que se había creado en esta ejecución"
    refute_output --partial "Traceback"
    [ "$(llamadas "(choque ")" -eq 5 ]
    ! dominio_existe "${USUARIO}-server1" || false
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/server1-vdb.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server1" ]
}

@test "ssoo-us con Ctrl+C mientras espera para reintentar: lo deshace y termina con 130" {
    local salida="$BATS_TEST_TMPDIR/salida" n
    MOCK_VIRT_INSTALL_CHOCA=5 CI_PROVISION_REINTENTO_SECS=60 bash "$SCRIPT" server1 > "$salida" 2>&1 &
    local pid=$!
    for (( n = 0; n < 200; n++ )); do
        grep -q "intento 2 de 5" "$salida" && break
        sleep 0.1
    done
    grep -q "intento 2 de 5" "$salida"
    kill -INT "$pid"
    local codigo=0
    wait "$pid" || codigo=$?
    [ "$codigo" -eq 130 ]
    grep -q "Interrumpido por el usuario." "$salida"
    ! grep -q "Traceback" "$salida" || false
    [ "$(llamadas "(choque ")" -eq 1 ]
    ! dominio_existe "${USUARIO}-server1" || false
    [ ! -e "$SILO/server1.qcow2" ]
    [ ! -e "$SILO/cloudinit-${USUARIO}-server1" ]
}
