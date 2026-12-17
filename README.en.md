# sentinela-pi 🛡️

[🇧🇷 Português](README.md) · 🇺🇸 English

*"Sentinela" is Portuguese for "sentry".* It watches your Raspberry Pi all day long: temperature, CPU, memory, disk, network and power **every 10 seconds**. It tells you **how the board went down** (power loss, unplugged, frozen, menu, terminal...) and builds **one report with charts per day** on its own.

Made for boards that stay on with nobody watching: kiosks, TV dashboards, shop-floor terminals and home servers.

- Runs as a **systemd service** from boot, as a **regular user** (not root), sandboxed by systemd.
- Lightweight: ~0.1 % CPU and ~22 MB RAM on a Pi 4.
- Works **offline**: everything is stored on the board itself.
- Pi 4, Pi 5 and newer (64-bit Raspberry Pi OS). On the Pi 5 it also reads fan, power supply and SSD.

> Logs, reports, messages and config comments are in Portuguese. This page explains them.

## What it records

| | |
|---|---|
| 🌡️ **Board health** | CPU (average and per core), frequency, temperature (peaks read every 1 s), throttling and under-voltage, RAM, swap, disk (usage and read/write), network, Wi-Fi signal |
| ⚠️ **Alerts** | high temperature, CPU/RAM/disk full, under-voltage, throttling, read-only disk, kernel disk errors, Wi-Fi dropped, no network, clock not synced |
| 🔌 **How the board stopped** | desktop menu · terminal (`sudo reboot/poweroff`, with user and TTY) · **power loss or unplugged** · **freeze** (watchdog) · reboot by [ocioso-pi](https://github.com/AlexanderLemos/ocioso-pi), with stop time, start time and downtime |
| 🐳 **Docker** (optional) | CPU and RAM per container |
| 🔥 **Culprits** | on CPU, RAM or temperature alerts, the top processes at that moment |

Files live in `~/sentinela_logs/`, one set per day: `.txt` to read, `.csv` for spreadsheets (`;` separator, `,` decimal) and `relatorios/relatorio_<board>_<day>.html`.

## Quick install

```bash
git clone https://github.com/AlexanderLemos/sentinela-pi.git
cd sentinela-pi
sudo bash install.sh
```

The installer **lists everything it will change and asks for confirmation** first. To only preview, changing nothing: `bash install.sh --simular`.

➡️ Step by step, offline install, checking, updating and uninstalling: **[INSTALL.md](INSTALL.md)**

## Day-to-day use

| To... | Command |
|---|---|
| Watch the board live | `sentinela-ao-vivo` (exit with `Ctrl+C`) |
| See how it shut down or rebooted | `grep ">>>" ~/sentinela_logs/atual.txt` |
| Today's report (HTML with charts) | `sentinela-relatorio` |
| One report per day for a period | `sentinela-relatorio --de 2026-01-01 --ate 2026-01-15` |
| Report for a shift | `sentinela-relatorio --inicio "2026-01-15 06:30" --fim "2026-01-15 15:00"` |
| Copy logs and reports to a USB stick | `sentinela-exportar --dias 2` |
| Service status | `systemctl status sentinela-pi` |

Daily reports are **built automatically**: at midnight, at boot and when coming back from a real shutdown. They open in any browser, offline.

What the log shows when the board comes back (*"DESLIGADA! Como: QUEDA DE ENERGIA..."* = *"SHUT DOWN! How: POWER LOSS or unplugged"*):

```
# >>> DESLIGADA! Como: QUEDA DE ENERGIA ou tomada puxada (desligou sem encerrar).
# >>> Parou em 2026-01-15 14:02:10  |  ligou em 2026-01-15 14:09:55  |  parada 7min 45s
```

➡️ Columns, alerts, shutdown causes, configuration and limitations: **[docs/how-it-works.md](docs/how-it-works.md)**

## Privacy and security

**What gets recorded (on the board only, nothing is sent anywhere):**
- names of the top processes during alerts;
- Wi-Fi network name and IPs in each session header;
- Docker container names, if you enable it;
- on terminal shutdowns, **the user and the sudo command** used.

Keep that in mind before sharing logs.

**How the service is protected:**
- Runs as a **regular user** with no root capabilities (empty `CapabilityBoundingSet=`, `NoNewPrivileges`).
- **Writes only to the log folder.** The rest of the system is read-only (`ProtectSystem=strict`, `ProtectHome=read-only`).
- Docker access is **off by default**. Members of the `docker` group are root-equivalent, so it is only granted with `--com-docker`.
- The installer validates its input, never runs the service as root, shows every change before making it, and downloads nothing besides official apt packages.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 AlexanderLemos
