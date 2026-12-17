#!/bin/bash
# Instala ou atualiza o sentinela-pi.  Ajuda:  bash install.sh --ajuda
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
NEW_HOST=""; RUN_USER="${SUDO_USER:-}"; PACOTES=""
WATCHDOG=1; JOURNAL=1; DOCKER=0; SIM=0; SIMULAR=0

ajuda() {
    cat <<'TXT'
Instala o sentinela-pi (monitoramento continuo da Raspberry Pi).

  sudo bash install.sh                        instala (mostra o que vai fazer e pede confirmacao)
  sudo bash install.sh --hostname pi-portaria tambem da um nome unico para a placa
  bash install.sh --simular                   so mostra o que faria, sem mudar nada

Opcoes:
  --hostname NOME   novo nome da placa: letras minusculas, numeros e hifen (ex.: pi-portaria)
  --usuario NOME    usuario dono dos logs e do servico (padrao: quem chamou o sudo)
  --com-docker      le o uso por container Docker (da ao servico acesso ao Docker; veja o README)
  --sem-watchdog    nao ativa o watchdog de hardware
  --sem-journal     nao torna o journal persistente (a causa dos desligamentos fica menos precisa)
  --pacotes PASTA   instala dependencias a partir de .deb nesta pasta (instalacao sem internet)
  --sim             nao pergunta (para scripts)
  --simular         so mostra o plano
TXT
}

while [ $# -gt 0 ]; do
    case "$1" in
        --hostname) NEW_HOST="${2:-}"; shift 2 ;;
        --usuario) RUN_USER="${2:-}"; shift 2 ;;
        --pacotes) PACOTES="${2:-}"; shift 2 ;;
        --com-docker) DOCKER=1; shift ;;
        --sem-watchdog) WATCHDOG=0; shift ;;
        --sem-journal) JOURNAL=0; shift ;;
        --sim|-y) SIM=1; shift ;;
        --simular) SIMULAR=1; shift ;;
        --ajuda|-h|--help) ajuda; exit 0 ;;
        *) echo "Opcao desconhecida: $1"; echo; ajuda; exit 1 ;;
    esac
done

erro() { echo "ERRO: $*" >&2; exit 1; }

# ---------------------------------------------------------------- validacoes (antes de mudar qualquer coisa)
if [ -n "$NEW_HOST" ] && ! [[ "$NEW_HOST" =~ ^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$ ]]; then
    erro "--hostname '$NEW_HOST' invalido. Use so letras minusculas, numeros e hifen (ex.: pi-portaria)."
fi
[ -z "$RUN_USER" ] && [ "$SIMULAR" = 1 ] && RUN_USER="$(id -un)"
[ -n "$RUN_USER" ] || erro "nao sei qual usuario vai ser o dono dos logs. Rode a partir do seu usuario com 'sudo bash install.sh' ou use --usuario NOME."
[[ "$RUN_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || erro "--usuario '$RUN_USER' invalido."
[ "$RUN_USER" != "root" ] || erro "o servico nao deve rodar como root. Rode a partir de um usuario comum (sudo bash install.sh) ou use --usuario NOME."
getent passwd "$RUN_USER" >/dev/null || erro "usuario '$RUN_USER' nao existe."
RUN_HOME="$(getent passwd "$RUN_USER" | cut -d: -f6)"
RUN_GROUP="$(id -gn "$RUN_USER")"
if [ -n "$PACOTES" ]; then
    [ -d "$PACOTES" ] || erro "--pacotes: pasta '$PACOTES' nao existe."
    compgen -G "$PACOTES/*.deb" >/dev/null || erro "--pacotes: nenhum .deb em '$PACOTES'."
fi
for f in sentinela-pi.py sentinela-ao-vivo sentinela-relatorio sentinela-exportar sentinela-pi.conf sentinela-pi.service; do
    [ -f "$DIR/$f" ] || erro "arquivo $f nao encontrado em $DIR."
done
command -v python3 >/dev/null || erro "python3 nao encontrado."
command -v systemctl >/dev/null || erro "este sistema nao usa systemd."

if [ -f /etc/default/sentinela-pi ]; then
    CONF_EXISTE=1
    LOG_DIR="$(sed -n 's/^LOG_DIR=//p' /etc/default/sentinela-pi | tail -1)"
else
    CONF_EXISTE=0
    LOG_DIR="$RUN_HOME/sentinela_logs"
fi
[[ "$LOG_DIR" =~ ^/[A-Za-z0-9/._-]+$ ]] || erro "LOG_DIR '$LOG_DIR' invalido (use um caminho absoluto sem espacos)."

GROUPS_OK=""
for g in video adm systemd-journal; do getent group "$g" >/dev/null && GROUPS_OK="$GROUPS_OK $g"; done
if [ "$DOCKER" = 1 ]; then
    getent group docker >/dev/null && GROUPS_OK="$GROUPS_OK docker" || echo "Aviso: grupo docker nao existe; --com-docker ignorado."
fi
GROUPS_OK="${GROUPS_OK# }"

NEED_PKGS=""
python3 -c "import psutil" 2>/dev/null || NEED_PKGS="python3-psutil"
command -v iw >/dev/null || NEED_PKGS="$NEED_PKGS iw"
NEED_PKGS="${NEED_PKGS# }"

# ---------------------------------------------------------------- plano
echo "O instalador vai:"
n=1; passo() { echo "  $n. $*"; n=$((n + 1)); }
if [ -n "$NEED_PKGS" ]; then
    if [ -n "$PACOTES" ]; then passo "instalar dependencias dos .deb em $PACOTES"
    else passo "instalar dependencias pelo apt: $NEED_PKGS"; fi
fi
[ -n "$NEW_HOST" ] && passo "mudar o nome da placa: $(hostname) -> $NEW_HOST  (/etc/hostname e /etc/hosts)"
passo "copiar os programas para /usr/local/bin/ (sentinela-pi.py, sentinela-ao-vivo, sentinela-relatorio, sentinela-exportar)"
if [ "$CONF_EXISTE" = 1 ]; then passo "MANTER a configuracao /etc/default/sentinela-pi (so acrescenta opcoes novas)"
else passo "criar a configuracao /etc/default/sentinela-pi"; fi
passo "criar a pasta de logs $LOG_DIR (dono: $RUN_USER)"
passo "instalar o servico sentinela-pi (usuario $RUN_USER, grupos: ${GROUPS_OK:-nenhum}) e iniciar no boot"
[ "$JOURNAL" = 1 ] && passo "tornar o journal do sistema persistente (limite 200 MB) - para saber como a placa desligou"
if [ "$WATCHDOG" = 1 ]; then
    if [ -e /dev/watchdog ]; then passo "ativar o watchdog de hardware: a placa REINICIA SOZINHA se travar por completo"
    else echo "     (sem /dev/watchdog nesta placa: watchdog de hardware nao sera ativado)"; fi
fi
if [ "$DOCKER" = 1 ]; then
    echo
    echo "ATENCAO --com-docker: o grupo docker da ao servico acesso equivalente a root."
    echo "O sentinela-pi so le os nomes e o uso dos containers, mas so use se confiar nesta instalacao."
fi
echo

if [ "$SIMULAR" = 1 ]; then echo "(--simular: nada foi alterado)"; exit 0; fi
[ "$(id -u)" -eq 0 ] || erro "rode com sudo:  sudo bash $0"
if [ "$SIM" = 0 ]; then
    read -r -p "Continuar? [s/N] " resp
    case "$resp" in s|S|sim|SIM) ;; *) echo "Cancelado. Nada foi alterado."; exit 0 ;; esac
fi

# ---------------------------------------------------------------- execucao
if [ -n "$NEED_PKGS" ]; then
    echo "== Dependencias"
    if [ -n "$PACOTES" ]; then
        echo "Pacotes que serao instalados (confira a origem):"
        sha256sum "$PACOTES"/*.deb
        dpkg -i "$PACOTES"/*.deb || erro "falha ao instalar os .deb (arquitetura ou versao diferente?)."
    else
        # shellcheck disable=SC2086
        apt-get install -y $NEED_PKGS || { apt-get update && apt-get install -y $NEED_PKGS; } \
            || erro "nao consegui instalar $NEED_PKGS. Sem internet? Veja 'Instalacao sem internet' no INSTALACAO.md."
    fi
    python3 -c "import psutil" || erro "python3-psutil nao ficou instalado."
fi

if [ -n "$NEW_HOST" ]; then
    echo "== Nome da placa"
    OLD_HOST="$(hostname)"
    hostnamectl set-hostname "$NEW_HOST"
    if grep -q '^127\.0\.1\.1' /etc/hosts; then
        sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$NEW_HOST/" /etc/hosts
    else
        printf '127.0.1.1\t%s\n' "$NEW_HOST" >> /etc/hosts
    fi
    echo "Nome alterado: $OLD_HOST -> $NEW_HOST"
fi

echo "== Programas"
install -m 755 "$DIR/sentinela-pi.py" /usr/local/bin/sentinela-pi.py
for t in sentinela-ao-vivo sentinela-relatorio sentinela-exportar; do install -m 755 "$DIR/$t" "/usr/local/bin/$t"; done

echo "== Configuracao"
if [ "$CONF_EXISTE" = 0 ]; then
    sed "s#^LOG_DIR=.*#LOG_DIR=$LOG_DIR#" "$DIR/sentinela-pi.conf" > /etc/default/sentinela-pi
    echo "Criada: /etc/default/sentinela-pi"
else
    ADDED=""
    while IFS= read -r line; do
        case "$line" in \#*|"") continue ;; esac
        key="${line%%=*}"
        grep -q "^$key=" /etc/default/sentinela-pi || { echo "$line" >> /etc/default/sentinela-pi; ADDED="$ADDED $key"; }
    done < "$DIR/sentinela-pi.conf"
    if [ -n "$ADDED" ]; then echo "Mantida; opcoes novas acrescentadas:$ADDED"; else echo "Mantida."; fi
fi
chown root:root /etc/default/sentinela-pi
chmod 644 /etc/default/sentinela-pi
install -d -m 755 -o "$RUN_USER" -g "$RUN_GROUP" "$LOG_DIR"

echo "== Servico"
sed -e "s#__USER__#$RUN_USER#" -e "s#__GROUPS__#$GROUPS_OK#" -e "s#__LOG_DIR__#$LOG_DIR#" \
    "$DIR/sentinela-pi.service" > /etc/systemd/system/sentinela-pi.service
chmod 644 /etc/systemd/system/sentinela-pi.service

if [ "$JOURNAL" = 1 ]; then
    echo "== Journal persistente"
    install -d /etc/systemd/journald.conf.d /var/log/journal
    printf '[Journal]\nStorage=persistent\nSystemMaxUse=200M\n' > /etc/systemd/journald.conf.d/90-sentinela-pi.conf
    systemd-tmpfiles --create --prefix /var/log/journal >/dev/null 2>&1 || true
    systemctl restart systemd-journald
    journalctl --flush >/dev/null 2>&1 || true
fi

if [ "$WATCHDOG" = 1 ] && [ -e /dev/watchdog ]; then
    echo "== Watchdog de hardware"
    install -d /etc/systemd/system.conf.d
    printf '[Manager]\nRuntimeWatchdogSec=14s\nRebootWatchdogSec=2min\n' > /etc/systemd/system.conf.d/90-sentinela-pi-watchdog.conf
    systemctl daemon-reexec
fi

systemctl daemon-reload
systemctl enable sentinela-pi.service
systemctl restart sentinela-pi.service
sleep 3
echo
systemctl --no-pager status sentinela-pi.service | head -12 || true
echo
if ! systemctl is-active --quiet sentinela-pi.service; then
    echo "ATENCAO: o servico nao esta ativo. Veja: journalctl -u sentinela-pi -n 30"
    exit 1
fi
echo "OK: sentinela-pi instalado e ATIVO."
echo "  Logs ............ $LOG_DIR"
echo "  Ver ao vivo ..... sentinela-ao-vivo"
echo "  Relatorio ....... sentinela-relatorio      ($LOG_DIR/relatorios/)"
echo "  Pendrive ........ sentinela-exportar --dias 2"
case "$(hostname)" in
    raspberrypi|pi|localhost)
        echo
        echo "Dica: o nome '$(hostname)' e generico. Com varias placas, de um nome unico:"
        echo "      sudo bash install.sh --hostname pi-portaria" ;;
esac
