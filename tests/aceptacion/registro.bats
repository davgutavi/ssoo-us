#!/usr/bin/env bats
# Tests de aceptación de ssoo-us (no se importan de ci-provision): el registro
# de provision en ~/.cache/ssoo-us/provision.log. Cada ejecución deja su
# inicio (con la orden), lo que crea y lo que elimina en el momento de hacerlo,
# y su código de salida. Con el entorno de ci-provision.bats.

setup() {
    load 'helpers'
    load 'bats/bats-support/load'
    load 'bats/bats-assert/load'
    preparar_entorno
    REGISTRO="$HOME/.cache/ssoo-us/provision.log"
}

@test "ssoo-us provision deja en el registro la orden, lo creado y el final" {
    run bash "$SCRIPT" --extra-disks server1
    assert_success
    [ -f "$REGISTRO" ]
    [[ "$(ls -l "$REGISTRO")" == -rw-------* ]]
    [[ "$(ls -ld "$HOME/.cache/ssoo-us")" == drwx------* ]]
    run cat "$REGISTRO"
    assert_output --partial "inicio: ssoo-us "
    assert_output --partial "provision --extra-disks server1"
    assert_output --partial "creado el disco $SILO/server1.qcow2"
    assert_output --partial "creado el disco $SILO/server1-vdb.qcow2"
    assert_output --partial "creada la carpeta $SILO/cloudinit-${USUARIO}-server1"
    assert_output --partial "creada la máquina ${USUARIO}-server1"
    assert_output --partial "fin: código 0"
}

@test "ssoo-us provision si falla a mitad: el registro dice lo creado, lo deshecho y el código" {
    export MOCK_VIRT_INSTALL_FALLA_TARDE=1
    run bash "$SCRIPT" server1
    assert_failure
    assert_output --partial "$HOME/.cache/ssoo-us/provision.log"
    local codigo="$status"
    run cat "$REGISTRO"
    assert_output --partial "creado el disco $SILO/server1.qcow2"
    assert_output --partial "eliminada la máquina ${USUARIO}-server1"
    assert_output --partial "eliminado $SILO/server1.qcow2"
    assert_output --partial "eliminado $SILO/cloudinit-${USUARIO}-server1"
    assert_output --partial "fin: código $codigo"
}

@test "ssoo-us --limpiar deja en el registro lo que elimina" {
    run bash "$SCRIPT" server1
    assert_success
    run bash "$SCRIPT" --limpiar --si server1
    assert_success
    run cat "$REGISTRO"
    assert_output --partial "provision --limpiar --si server1"
    assert_output --partial "eliminada la máquina ${USUARIO}-server1"
    assert_output --partial "eliminado $SILO/server1.qcow2"
}

@test "ssoo-us el registro no guarda la contraseña de --ssh-pass" {
    run bash "$SCRIPT" --dry-run --ssh-pass Secreta1 server1
    assert_success
    run cat "$REGISTRO"
    assert_output --partial "--ssh-pass '***' server1"
    refute_output --partial "Secreta"
    assert_output --partial "fin: código 0"
}

@test "ssoo-us el registro dice qué imagen descarga y qué disco copia de ubuntu-base" {
    rm -f "$SILO/noble-server-cloudimg-amd64.img"
    run bash "$SCRIPT" --no-wait server1
    assert_success
    run bash "$SCRIPT" --imagen ubuntu-base --glusterfs gluster-base
    assert_success
    run cat "$REGISTRO"
    assert_output --partial "creada la imagen $SILO/noble-server-cloudimg-amd64.img"
    assert_output --partial "creado el disco $SILO/gluster-base.qcow2"
}
