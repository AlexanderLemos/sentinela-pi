# Changelog

## 1.0.0 (2026-12-17)

🇧🇷 Primeira versão pública:
- Leitura a cada 10 s (picos a cada 1 s) de CPU, frequência, temperatura, throttling/subtensão, RAM, swap, disco, rede, Wi-Fi e Docker; no Pi 5, também ventoinha, fonte e SSD.
- Causa de cada desligamento ou reinício: ocioso-pi, terminal (sudo), menu, queda de energia/tomada, travamento.
- Relatório HTML com gráficos, um por dia, gerado sozinho; relatório de intervalo de horas; exportação para pendrive.
- Serviço como usuário comum, isolado pelo systemd. Docker opcional (`--com-docker`).
- Instalador com validação de entrada, plano e confirmação, `--simular` e instalação sem internet (`--pacotes`).

🇺🇸 First public release:
- 10 s readings (1 s peaks) of CPU, frequency, temperature, throttling/under-voltage, RAM, swap, disk, network, Wi-Fi and Docker; on the Pi 5, also fan, power supply and SSD.
- Cause of every shutdown or reboot: ocioso-pi, terminal (sudo), desktop menu, power loss/unplugged, freeze.
- Daily HTML report with charts, built automatically; time-range reports; USB export.
- Service runs as a regular user, sandboxed by systemd. Docker is optional (`--com-docker`).
- Installer with input validation, plan and confirmation, `--simular` (dry run) and offline install (`--pacotes`).
