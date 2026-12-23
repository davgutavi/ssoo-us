#!/usr/bin/env bats
# Tests de aceptación de ssoo-us (no se importan de ci-provision): si una máquina
# se apaga (o se elimina) mientras provision la espera, deja de esperarla y lo
# dice. Con el entorno de ci-provision.bats y el virsh de mocks-ssoo-us.

setup() {
    load 'helpers'
    load 'bats/bats-support/load'
    load 'bats/bats-assert/load'
    preparar_entorno
    export PATH="$ACEPTACION_DIR/mocks-ssoo-us:$PATH"
    # Si no se diera cuenta, los tests tardarían un minuto y fallarían
    export CI_PROVISION_WAIT_TIMEOUT=60
}

# apagar_al_crearse DOMINIO [ESTADO]: en segundo plano, en cuanto existe
apagar_al_crearse() {
    local estado="$MOCK_STATE/dominios/$1/estado" nuevo="${2:-shut off}"
    ( for _ in $(seq 300); do
          if [[ -s "$estado" ]]; then sleep 1; echo "$nuevo" > "$estado"; exit 0; fi
          sleep 0.1
      done ) >/dev/null 2>&1 3>&- &
}

# eliminar_al_crearse DOMINIO: como con virsh destroy y undefine seguidos
eliminar_al_crearse() {
    local dir="$MOCK_STATE/dominios/$1"
    ( for _ in $(seq 300); do
          if [[ -s "$dir/estado" ]]; then sleep 1; mv "$dir" "$MOCK_STATE/eliminado-$1"; exit 0; fi
          sleep 0.1
      done ) >/dev/null 2>&1 3>&- &
}

# «! dominio_existe X» no hace fallar un test de bats si no es la última línea
no_existe() { [[ ! -d "$MOCK_STATE/dominios/$1" ]]; }

@test "ssoo-us la máquina se apaga durante la espera: deja de esperarla, lo dice y propone --limpiar" {
    apagar_al_crearse "${USUARIO}-server1"
    MOCK_AGENT_DELAY=999 run bash "$SCRIPT" server1
    assert_failure 72
    assert_output --partial "ERROR [72] La orden ha terminado, pero no consta que esta máquina haya quedado bien configurada:"
    assert_output --partial "  ${USUARIO}-server1: se ha apagado antes de terminar de configurarse"
    assert_output --regexp "AVISO: ${USUARIO}-server1 se ha apagado tras [0-9]s, antes de que constara"
    assert_output --partial "repita la orden añadiendo --limpiar"
    refute_output --partial "no ha(n) terminado en"
    refute_output --partial "se apagan en su primer reinicio"
    # Ni se expulsa el medio ni se reinicia; se conserva y sale el resumen
    [ "$(llamadas 'change-media')" -eq 0 ]
    [ "$(llamadas '^virsh start')" -eq 0 ]
    dominio_existe "${USUARIO}-server1"
    assert_output --partial "Máquina      : ${USUARIO}-server1"
    assert_output --partial "Estado       : se apagó durante la espera; puede estar a medio configurar"
    grep -q "^Estado       : se apagó" "$SILO/server1-ficha.txt"
    # En una máquina suelta no se habla de los nodos
    refute_output --partial "los 4 nodos"
}

@test "ssoo-us la máquina falla (crashed) durante la espera: igual que si se apaga" {
    apagar_al_crearse "${USUARIO}-server1" crashed
    MOCK_AGENT_DELAY=999 run bash "$SCRIPT" server1
    assert_failure 72
    assert_output --partial "  ${USUARIO}-server1: se ha apagado antes de terminar de configurarse"
    assert_output --partial "${USUARIO}-server1 se ha apagado tras"
}

@test "ssoo-us la base GlusterFS se apaga durante la espera: error 70 y se deshace" {
    apagar_al_crearse "${USUARIO}-gluster-base"
    MOCK_AGENT_DELAY=999 run bash "$SCRIPT" --glusterfs gluster-base
    assert_failure 70
    assert_output --partial "se ha apagado antes de que constara que cloud-init"
    refute_output --partial "--limpiar"
    no_existe "${USUARIO}-gluster-base"
    [ ! -e "$SILO/gluster-base.qcow2" ]
}

@test "ssoo-us un nodo del clúster se apaga durante la espera: los demás se terminan" {
    qemu-img create -q -f qcow2 "$SILO/mibase.qcow2" 40G
    apagar_al_crearse "${USUARIO}-server2"
    # running al principio, para que el nodo se apague antes de que terminen todos
    MOCK_CI_RUNNING=4 run bash "$SCRIPT" --gluster-cluster --base mibase.qcow2 --imagen noble
    assert_failure 72
    assert_output --partial "  ${USUARIO}-server2: se ha apagado antes de terminar de configurarse"
    assert_output --partial "${USUARIO}-server2 se ha apagado tras"
    assert_output --partial "a medio configurar: ${USUARIO}-server2"
    # --limpiar los rehace todos, y hay que decirlo; con --base no se habla de la base
    assert_output --partial "los 4 nodos, no solo esos"
    refute_output --partial "Para aprovechar la imagen base"
    assert_output --regexp "server2 +192.168.7.11 +hostname server2  OJO: se apagó durante la espera"
    refute_output --regexp "hostname server3  OJO"
    refute_output --partial "se apagan en su primer reinicio"
    local n
    for n in server1 server3 server4; do
        assert_output --partial "✔ ${USUARIO}-$n reiniciada"
    done
    refute_output --partial "✔ ${USUARIO}-server2"
    [ "$(llamadas "^virsh start ${USUARIO}-server2\$")" -eq 0 ]
}

@test "ssoo-us un nodo se apaga y la base se ha construido en la misma orden: propone aprovecharla con --base" {
    apagar_al_crearse "${USUARIO}-server4"
    MOCK_CI_RUNNING=4 run bash "$SCRIPT" --gluster-cluster
    assert_failure 72
    assert_output --partial "  ${USUARIO}-server4: se ha apagado antes de terminar de configurarse"
    assert_output --partial "${USUARIO}-server4 se ha apagado tras"
    assert_output --partial "añada también: --base gluster-base.qcow2"
    # Y esa orden vale: conserva la base y rehace los nodos
    run bash "$SCRIPT" --si --no-wait --gluster-cluster --limpiar --base gluster-base.qcow2 </dev/null
    assert_success
    refute_output --partial "gluster-base.qcow2 eliminado"
    dominio_existe "${USUARIO}-server4"
}

@test "ssoo-us la máquina se elimina durante la espera: deja de esperarla, sin resumen ni ficha" {
    eliminar_al_crearse "${USUARIO}-server1"
    MOCK_AGENT_DELAY=999 run bash "$SCRIPT" server1
    assert_failure 72
    assert_output --partial "  ${USUARIO}-server1: se ha eliminado durante la espera"
    assert_output --partial "${USUARIO}-server1 ya no existe: se ha eliminado durante la espera"
    refute_output --partial "no ha(n) terminado en"
    refute_output --partial "--limpiar"
    refute_output --partial "se apagan en su primer reinicio"
    refute_output --partial "Máquina      :"
    [ ! -e "$SILO/server1-ficha.txt" ]
}

@test "ssoo-us un nodo se elimina durante la espera: ficha solo de los demás" {
    qemu-img create -q -f qcow2 "$SILO/mibase.qcow2" 40G
    eliminar_al_crearse "${USUARIO}-server2"
    MOCK_CI_RUNNING=4 run bash "$SCRIPT" --gluster-cluster --base mibase.qcow2 --imagen noble
    assert_failure 72
    assert_output --partial "se ha eliminado durante la espera"
    assert_output --partial "${USUARIO}-server2 ya no existe"
    assert_output --partial "hostname server2  OJO: eliminada mientras se creaba"
    [ ! -e "$SILO/server2-ficha.txt" ]
    [ -e "$SILO/server1-ficha.txt" ]
    [ -e "$SILO/server4-ficha.txt" ]
}

@test "ssoo-us ni un fallo puntual de virsh ni otros estados cuentan como apagada" {
    MOCK_DOMSTATE="in shutdown|paused|FALLA|CAIDO|" MOCK_AGENT_DELAY=6 run bash "$SCRIPT" server1
    assert_success
    [ "$(cat "$MOCK_STATE/domstate-n")" -ge 4 ]
    assert_output --partial "✔ ${USUARIO}-server1 operativa"
    assert_output --partial "✔ ${USUARIO}-server1 reiniciada"
    refute_output --partial "se ha apagado"
    refute_output --partial "ya no existe"
    refute_output --partial "Estado       :"
}

@test "ssoo-us la máquina se apaga tras el arranque final: no agota el tiempo ni dice que está reiniciada" {
    MOCK_SE_APAGA_AL_ARRANCAR=1 run bash "$SCRIPT" server1
    assert_success
    assert_output --partial "✔ ${USUARIO}-server1 operativa"
    assert_output --partial "${USUARIO}-server1 se ha apagado después de volver a arrancarla"
    assert_output --partial "Estado       : apagada (arránquela con: virsh start ${USUARIO}-server1)"
    refute_output --partial "✔ ${USUARIO}-server1 reiniciada"
    refute_output --partial "no han vuelto a responder"
    refute_output --partial "--limpiar"
    assert_equal "$(llamadas "^virsh destroy")" 0
}

@test "ssoo-us la máquina no responde tras el arranque final: la vuelve a arrancar una vez" {
    export CI_PROVISION_WAIT_TIMEOUT=3
    MOCK_NO_RESPONDE_HASTA="${USUARIO}-server1:2" run bash "$SCRIPT" server1
    assert_success
    assert_output --partial "AVISO: ${USUARIO}-server1 no responde 3s después de arrancarla: se apaga a la fuerza y se"
    assert_output --partial "✔ ${USUARIO}-server1 reiniciada: ya puede reiniciarla desde dentro y tomar instantáneas."
    assert_equal "$(llamadas "^virsh destroy ${USUARIO}-server1\$")" 1
}

@test "ssoo-us la máquina no responde tras el arranque final y no se puede volver a arrancar: dice que está apagada y cómo arrancarla" {
    export CI_PROVISION_WAIT_TIMEOUT=3 MOCK_START_FALLA_DESDE="${USUARIO}-server1:2"
    MOCK_NO_RESPONDE_HASTA="${USUARIO}-server1:2" run bash "$SCRIPT" server1
    assert_success
    assert_output --partial "AVISO: ${USUARIO}-server1 ha quedado apagada: no se ha podido volver a arrancar."
    assert_output --partial "cannot allocate memory"
    assert_output --partial "Estado       : apagada (arránquela con: virsh start ${USUARIO}-server1)"
    refute_output --partial "no han vuelto a responder"
    refute_output --partial "✔ ${USUARIO}-server1 reiniciada"
}

@test "ssoo-us con Ctrl+C mientras vuelve a arrancar la máquina que no responde: la conserva" {
    export CI_PROVISION_WAIT_TIMEOUT=3 MOCK_SENAL="destroy:INT"
    MOCK_NO_RESPONDE_HASTA="${USUARIO}-server1:2" run bash "$SCRIPT" server1
    assert_failure 130
    refute_output --partial "Deshaciendo"
    refute_output --partial "Traceback"
    dominio_existe "${USUARIO}-server1"
    [ -e "$SILO/server1.qcow2" ]
}

@test "ssoo-us con Ctrl+C mientras espera otra vez a la que ha vuelto a arrancar: la conserva encendida" {
    export CI_PROVISION_WAIT_TIMEOUT=3 MOCK_SENAL="domifaddr:INT"
    export MOCK_SENAL_TRAS_ARRANQUES="${USUARIO}-server1:2"
    MOCK_NO_RESPONDE_HASTA="${USUARIO}-server1:2" run bash "$SCRIPT" server1
    assert_failure 130
    assert_output --partial "se apaga a la fuerza y se"
    refute_output --partial "Deshaciendo"
    assert_equal "$(cat "$MOCK_STATE/dominios/${USUARIO}-server1/estado")" "running"
    [ -e "$SILO/server1.qcow2" ]
}

@test "ssoo-us cloud-init termina con errores: quita el medio, da el resumen y la ficha, y error 72" {
    MOCK_CI_RESULT_DE="${USUARIO}-server1:error" run bash "$SCRIPT" server1
    assert_failure 72
    assert_output --partial "cloud-init informa de errores"
    assert_output --partial "IP           :"
    assert_output --partial "ERROR [72] La orden ha terminado, pero no consta que esta máquina haya quedado bien configurada:"
    assert_output --partial "  ${USUARIO}-server1: cloud-init ha terminado con errores"
    assert_output --partial "ssoo-us diagnosis server1"
    assert_output --partial "Lo creado se conserva: no se deshace nada."
    [ -e "$SILO/server1-ficha.txt" ]
    dominio_existe "${USUARIO}-server1"
    [ "$(llamadas 'change-media')" -ge 1 ]
}

@test "ssoo-us con --no-wait, o si no se puede consultar cloud-init y se da por terminada: 0" {
    run bash "$SCRIPT" --no-wait server1
    assert_success
    refute_output --partial "ERROR [72]"
    MOCK_EXEC_UNSUPPORTED=1 run bash "$SCRIPT" --limpiar --si server2
    assert_success
    assert_output --partial "se da por terminado"
    refute_output --partial "ERROR [72]"
}
