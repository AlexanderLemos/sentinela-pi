#!/bin/bash
# Remove o sentinela-pi. Os logs nunca sao apagados. Use --tudo para apagar tambem a configuracao.
set -euo pipefail
TUDO=0; [ "${1:-}" = "--tudo" ] && TUDO=1
[ "$(id -u)" -eq 0 ] || { echo "ERRO: rode com sudo:  sudo bash $0"; exit 1; }
LOG_DIR="$(sed -n 's/^LOG_DIR=//p' /etc/default/sentinela-pi 2>/dev/null | tail -1)"
systemctl disable --now sentinela-pi.service 2>/dev/null || true
rm -f /etc/systemd/system/sentinela-pi.service /usr/local/bin/sentinela-pi.py \
      /usr/local/bin/sentinela-ao-vivo /usr/local/bin/sentinela-relatorio /usr/local/bin/sentinela-exportar
if [ -f /etc/systemd/system.conf.d/90-sentinela-pi-watchdog.conf ]; then
    rm -f /etc/systemd/system.conf.d/90-sentinela-pi-watchdog.conf
    systemctl daemon-reexec
    echo "Watchdog de hardware desativado."
fi
if [ -f /etc/systemd/journald.conf.d/90-sentinela-pi.conf ]; then
    rm -f /etc/systemd/journald.conf.d/90-sentinela-pi.conf
    systemctl restart systemd-journald
    echo "Journal voltou ao padrao (registros ja gravados em /var/log/journal mantidos)."
fi
systemctl daemon-reload
if [ "$TUDO" = 1 ]; then rm -f /etc/default/sentinela-pi; echo "Configuracao apagada."; fi
echo "sentinela-pi removido. Logs mantidos em: ${LOG_DIR:-(desconhecido)}"
