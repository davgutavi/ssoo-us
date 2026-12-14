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
    assert_output --partial "virt-install ha terminado con el código $codigo"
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
    # Una simulación no crea nada
    refute_output --partial "creada"
    refute_output --partial "creado"
}

@test "ssoo-us con la contraseña de --ssh-pass en la orden avisa de que se ve; con '-', no" {
    run bash "$SCRIPT" --dry-run --ssh-pass Secreta1 server1
    assert_success
    assert_output --partial "Aviso: la contraseña de --ssh-pass la pueden ver los demás usuarios del servidor"
    assert_output --partial "'--ssh-pass -': te la pide por teclado."
    # Creando la máquina de verdad, antes que nada
    run bash "$SCRIPT" --ssh-pass Secreta1 web
    assert_success
    [[ "${lines[0]}" == "Aviso: la contraseña de --ssh-pass"* ]]
    assert_output --partial "Creando el disco web.qcow2"
    # Y en el clúster
    run bash "$SCRIPT" --dry-run --gluster-cluster --ssh-pass Clave1
    assert_success
    assert_output --partial "Aviso: la contraseña de --ssh-pass la pueden ver los demás usuarios del servidor"
    # Con '-' (la contraseña llega por teclado o, desde el asistente, por el entorno)
    export CI_PROVISION_SSH_PASS=Secreta1
    run bash "$SCRIPT" --dry-run --ssh-pass - server1
    unset CI_PROVISION_SSH_PASS
    assert_success
    refute_output --partial "Aviso: la contraseña"
    # Si los datos no son válidos, solo el error
    run bash "$SCRIPT" --dry-run --ssh-pass "contraseñá" server1
    assert_failure 14
    refute_output --partial "Aviso: la contraseña"
    # Sin --ssh-pass, nada
    run bash "$SCRIPT" --dry-run server1
    assert_success
    refute_output --partial "Aviso: la contraseña"
    # Sale antes de comprobar el entorno, que puede crear cosas o tardar (la
    # descarga de la imagen base): también si el entorno no vale
    rm -f "$HOME/.ssh/id_rsa.pub"
    run bash "$SCRIPT" --dry-run --ssh-pass Secreta1 server1
    assert_failure 31
    assert_output --partial "Aviso: la contraseña de --ssh-pass la pueden ver los demás usuarios del servidor"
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
    # Los ficheros temporales de la descarga no son del alumno
    refute_output --partial ".descargando."
}

@test "ssoo-us si no se puede eliminar una máquina, el registro no la da por eliminada" {
    export PATH="$ACEPTACION_DIR/mocks-ssoo-us:$PATH"
    run bash "$SCRIPT" server1
    assert_success
    MOCK_FALLA="undefine" run bash "$SCRIPT" --limpiar --si server1
    assert_failure 21
    dominio_existe "${USUARIO}-server1"
    run cat "$REGISTRO"
    refute_output --partial "eliminada la máquina"
    assert_output --partial "ERROR [21] No se ha podido eliminar el dominio '${USUARIO}-server1'"
    assert_output --partial "fin: código 21"
}

@test "ssoo-us la ayuda, --version y una opción mal escrita no dejan registro" {
    run bash "$SCRIPT" -h
    assert_success
    run bash "$SCRIPT" --version
    assert_success
    run bash "$SCRIPT" --ssh-pass=Secreta1 server1
    assert_failure 12
    run bash "$SCRIPT" --opcion-que-no-existe server1
    assert_failure 12
    [ ! -e "$REGISTRO" ]
}
