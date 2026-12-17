# How sentinela-pi works

[🇧🇷 Português](funcionamento.md) · 🇺🇸 English

> Column names, alerts and log text are in Portuguese. This page translates them.

## Read cycle

- **Every 1 s** (`FAST_INTERVAL`): quick read of temperature, frequency and throttling, to catch peaks.
- **Every 10 s** (`INTERVAL`): one line with everything is written to the day's `.txt` and `.csv`.
- **Every full hour**: an hourly summary in the `.txt`. On stop, a session summary.
- **Every 60 s**: per-container Docker usage, power supply voltage (Pi 5) and kernel errors.

## Files (`~/sentinela_logs/`)

| File | Content |
|---|---|
| `sentinela_<board>_<day>.txt` | human-readable: aligned columns, summaries, events |
| `sentinela_<board>_<day>.csv` | spreadsheet (`;` separator, `,` decimal) with every column |
| `sentinela_<board>_<day>_eventos.csv` | events: `host;data_hora;tipo;detalhe` |
| `sentinela_<board>_<day>_docker.csv` | CPU and RAM per container |
| `atual.txt` | shortcut to today's `.txt` |
| `relatorios/relatorio_<board>_<day>.html` | one-day report with charts |
| `exportacoes/` | `sentinela-exportar` zips when no USB stick is present |

About 2–3 MB per day. Files older than `RETENTION_DAYS` are deleted, but **only once the clock is synced**, so good logs are never removed because of a wrong date.

## `.txt` columns

| Column | Meaning |
|---|---|
| `UPTIME` | time since boot |
| `CPU%` | average usage of all cores in the interval |
| `FREQ` / `F.MIN` | frequency now / lowest in the interval (a drop under load = throttling) |
| `TEMP` / `T.MAX` | temperature now / highest in the interval |
| `FAN`, `FONTE`, `SSD` | fan rpm, 5 V supply, SSD temperature. Shown only if present. |
| `RAM USADA`, `RAM%`, `SWAP%`, `DISCO%` | memory and disk usage |
| `LEIT/s`, `ESCR/s` | disk read and write |
| `REDE RX/s`, `TX/s` | network received and sent (physical interfaces only) |
| `WIFI` | signal in dBm (−30 great, −67 good, −80 poor), `OFF` = disconnected |
| `ESTADO` | `OK` or the list of alerts |

The `.csv` also has: per-core CPU, load average, core voltage, throttling code, network totals and clock-synced flag.

## Alerts (`ESTADO` column)

| Alert | Meaning |
|---|---|
| `TEMP-ALTA` | temperature ≥ `TEMP_ALERT` (80 °C) |
| `CPU-ALTA`, `RAM-ALTA`, `DISCO-CHEIO` | CPU / RAM / disk ≥ 90 % (configurable) |
| `DISCO-SOMENTE-LEITURA` | filesystem became read-only (failing SD/SSD) |
| `DISCO-ERRO` | kernel reported a disk error |
| `SUBTENSAO`, `FREQ-LIMITADA`, `THROTTLE`, `LIMITE-TEMP` | under-voltage, frequency capped, throttled, soft temperature limit |
| `THROTTLE-OCORREU` | an event shorter than 1 s, recorded by the board |
| `WIFI-CAIU`, `SEM-REDE` | Wi-Fi dropped / no interface connected |
| `RELOGIO-NAO-SINC` | clock not synced yet: dates are suspect |
| `FAN-PARADA`, `FONTE-BAIXA` | Pi 5: fan stopped while hot / supply < 4.8 V |

On CPU, RAM and temperature alerts, the log lists the top processes at that moment (at most once per minute).

## How the board stopped

When the board comes back, the `.txt` shows a `# >>> REINICIADA!` (rebooted) or `# >>> DESLIGADA!` (shut down) block, with stop time, start time and downtime. The `_eventos.csv` gets a `REINICIO` or `DESLIGAMENTO` line with the category:

| Category | What happened | How sentinela-pi knows |
|---|---|---|
| `ocioso` | automatic reboot by [ocioso-pi](https://github.com/AlexanderLemos/ocioso-pi) | `ocioso-pi` service log |
| `reinicio-terminal` / `desligamento-terminal` | `sudo reboot` / `sudo poweroff` (shows command, user and TTY) | `sudo` log |
| `reinicio-sistema` / `desligamento-sistema` | desktop menu, or a command without sudo | `systemd-logind` |
| `queda-energia` | went down **without shutting down** and came back "cold": power loss or unplugged | firmware reset register |
| `travamento` | went down **without shutting down** and came back "warm": the board froze and the watchdog rebooted it | firmware reset register |
| `sem-encerramento` | went down without shutting down, on a board that doesn't report cold/warm (e.g. Pi 5) | — |
| `encerrada` | normal shutdown, origin not found | — |

The sources are the previous boot's **persistent journal** and, on the Pi 4, the firmware reset register (`/proc/device-tree/chosen/bootloader/rsts`): `0x1000` = power-on, `0x20` = reboot/watchdog.

**Limits:**
- The desktop menu and a sudo-less `reboot` look the same.
- So do power loss and unplugging: for the board they are the same thing.
- Failed sudo attempts (wrong password) are ignored.

## HTML reports

`sentinela-relatorio` builds `relatorios/relatorio_<board>_<day>.html`, **one per day**. Each report has:
- summary cards;
- charts of temperature (with alert line), CPU, frequency, RAM, network, disk and Wi-Fi, with values on hover;
- a **shutdowns and reboots** table;
- events, an hourly summary and Docker.

On the charts, vertical lines mark each stop: grey for a normal reboot, blue for a shutdown, red for power loss or freeze.

They are built **automatically**:
- at midnight, the day that just ended;
- at boot, any missing days;
- after a real shutdown, today as well.

A day is rebuilt only if its data changed.

| Option | Effect |
|---|---|
| `--dias N` / `--de D --ate D` | one file per day in the period |
| `--junto` | the whole period in one file |
| `--inicio "YYYY-MM-DD HH:MM" --fim "..."` | that time range only (e.g. a shift) |
| `--pendentes [--incluir-hoje]` | only missing days (used by the service) |

`sentinela-exportar [--dias N | --de D --ate D]` builds a `.zip` with the logs plus a `relatorios/` folder (one HTML per day). The zip goes to the first writable USB stick or, if there is none, to `~/sentinela_logs/exportacoes/`.

## Configuration (`/etc/default/sentinela-pi`)

After editing, run `sudo systemctl restart sentinela-pi`.

| Option | Default | |
|---|---|---|
| `LOG_DIR` | `~/sentinela_logs` | log folder |
| `INTERVAL` / `FAST_INTERVAL` | `10` / `1` | seconds between lines / quick reads |
| `RETENTION_DAYS` | `30` | days of history |
| `TEMP_ALERT`, `CPU_ALERT`, `RAM_ALERT`, `DISK_ALERT` | `80`, `90`, `90`, `90` | alert thresholds |
| `FONTE_MIN_V`, `FAN_TEMP` | `4.8`, `60` | Pi 5: minimum supply voltage; temperature at which a stopped fan becomes an alert |
| `SYNC_SECONDS` | `10` | physical write to the card every N s. Higher = less wear, more loss on power failure. |
| `DOCKER_INTERVAL` | `60` | `0` disables Docker |
| `NET_IFACES` | empty | empty = automatic; or e.g. `wlan0,eth0` |
| `RELATORIO_DIARIO` | `1` | `0` = don't build reports automatically |
| `OCIOSO_UNIT` | `ocioso-pi` | idle-reboot service name, to recognize its reboots |

## Robustness

- **If the program dies**, systemd restarts it in 5 s.
- **If it hangs without dying**, the service watchdog restarts it in 90 s.
- **If the whole board freezes**, the hardware watchdog reboots it in ~14 s.
- **Writes:** lines reach the card (`fsync`) every 10 s. A power loss loses at most the last line. On return, the interrupted session's summary is rebuilt from the CSV.
- **Transient failures:** a failing sensor shows `-` and never crashes the monitor.
- **Low priority** (`Nice=10`): it doesn't compete for CPU with the board's real work.

## Pi 4 vs Pi 5

sentinela-pi detects on its own: model, core count, frequency range, fan, PMIC (power supply), NVMe SSD and battery-backed RTC.

Pi 5 support follows the official documentation but has not been validated on real hardware yet. The fan is only detected if it is connected before power-on.

## Limitations

- **Temperature:** only the CPU sensor; there is no ambient sensor.
- **Pi 4 clock:** it has no RTC. When it boots offline, dates are wrong until sync and the `RELOGIO-NAO-SINC` alert shows up.
- **Pi 5 supply:** it reports voltage only, not current.
- **Docker:** a container's RAM is the sum of its processes' RAM (a good approximation).
