# Installing sentinela-pi

[🇧🇷 Português](INSTALACAO.md) · 🇺🇸 English

> The installer and the program speak Portuguese. Translations of the key messages are given below.

## Before you start

- **Board:** Raspberry Pi 4, Pi 5 or newer, with **64-bit Raspberry Pi OS** (Debian 12 or 13).
- **A regular user with sudo.** The default Raspberry Pi OS user has it. The service runs as that user, never as root.
- **Internet**, to install two official dependencies (`python3-psutil` and `iw`). Offline? See [option C](#option-c-offline-usb-stick).
- **Several boards?** Pick a **unique name** for each first, using only lowercase letters, digits and hyphens (e.g. `pi-lobby`, `pi-desk`). Otherwise logs from different boards get mixed up.

Type all commands in the board's **Terminal** (menu › Accessories › Terminal) or over SSH, **as your user**. Do not log in as root.

## Option A: online (git), recommended

```bash
git clone https://github.com/AlexanderLemos/sentinela-pi.git
cd sentinela-pi
sudo bash install.sh --hostname pi-lobby      # use this board's name
```

The installer first lists what it will do (*"O instalador vai:"* = *"The installer will:"*):
1. install dependencies;
2. rename the board;
3. copy the programs;
4. create the config;
5. create the log folder;
6. install the service;
7. make the journal persistent;
8. enable the hardware watchdog.

Then it asks `Continuar? [s/N]` (*"Continue? [y/N]"*). Type `s` and press Enter. At the end you should see **`OK: sentinela-pi instalado e ATIVO.`** (*"installed and ACTIVE"*).

To keep the current board name, run just `sudo bash install.sh`.

## Option B: online, without git

```bash
wget https://github.com/AlexanderLemos/sentinela-pi/archive/refs/heads/main.zip -O sentinela-pi.zip
unzip sentinela-pi.zip
cd sentinela-pi-main
sudo bash install.sh --hostname pi-lobby
```

## Option C: offline (USB stick)

You need a computer with internet and another board with the **same OS**, or a board that has internet for a few minutes.

1. **Download sentinela-pi:** on the repository page, **Code › Download ZIP**.
2. **Download the dependencies** on a board with internet and the same Raspberry Pi OS:
   ```bash
   mkdir ~/pacotes && cd ~/pacotes
   apt download python3-psutil iw
   ```
3. **Copy to the USB stick** `sentinela-pi-main.zip` and the `pacotes` folder.
4. **On the offline board**, copy them to your home folder. FAT/exFAT sticks do not keep Linux permissions, so do not install directly from the stick:
   ```bash
   ls /media/$USER/                                  # stick name, e.g. MYSTICK
   cp -r /media/$USER/MYSTICK/sentinela-pi-main.zip /media/$USER/MYSTICK/pacotes ~/
   cd ~ && unzip sentinela-pi-main.zip && cd sentinela-pi-main
   sudo bash install.sh --hostname pi-lobby --pacotes ~/pacotes
   ```
   The installer prints each `.deb`'s **SHA256** before installing, so you can check where it came from.

## Installer options

| Option | What it does |
|---|---|
| `--hostname NAME` | gives the board a unique name |
| `--simular` | dry run: only shows the plan (no sudo needed) |
| `--com-docker` | per-container CPU/RAM **with names**. Without it, containers show as short IDs. ⚠️ Gives the service Docker access, which is root-equivalent. |
| `--sem-watchdog` | do not enable the hardware watchdog |
| `--sem-journal` | do not make the journal persistent. Shutdown causes become less precise. |
| `--usuario NAME` | another user to own the logs (default: whoever ran sudo) |
| `--pacotes DIR` | install dependencies from the `.deb` files in DIR (offline) |
| `--sim` | do not ask (for scripts) |

## What the installer changes

| Where | What | Undone by `uninstall.sh`? |
|---|---|---|
| `/usr/local/bin/` | `sentinela-pi.py`, `sentinela-ao-vivo`, `sentinela-relatorio`, `sentinela-exportar` | yes |
| `/etc/systemd/system/sentinela-pi.service` | the service, enabled at boot | yes |
| `/etc/default/sentinela-pi` | configuration. **Yours is kept** on updates. | only with `--tudo` |
| `~/sentinela_logs/` | log folder | **no** (your data stays) |
| `/etc/systemd/journald.conf.d/90-sentinela-pi.conf` | persistent journal (up to 200 MB) | yes |
| `/etc/systemd/system.conf.d/90-sentinela-pi-watchdog.conf` | hardware watchdog (reboots the board if it freezes for 14 s) | yes |
| `/etc/hostname`, `/etc/hosts` | only with `--hostname` | no |
| `python3-psutil`, `iw` packages | only if not installed yet | no |

## Check that it works

```bash
systemctl is-active sentinela-pi     # should print: active
head -12 ~/sentinela_logs/atual.txt  # session header
sentinela-ao-vivo                    # a new line every 10 s (exit with Ctrl+C)
```

**Recommended test:** reboot with `sudo reboot`. When the board is back, run `grep ">>>" ~/sentinela_logs/atual.txt`. You should see *"REINICIADA! Como: Reiniciada pelo terminal"* (*"REBOOTED! How: rebooted from the terminal"*), with the sudo command, user and TTY.

## Update

```bash
cd sentinela-pi && git pull && sudo bash install.sh
```

Without git, download the .zip again (option B or C) and run `install.sh`. Configuration and logs are kept. New config options are appended automatically.

## Uninstall

```bash
sudo bash uninstall.sh          # removes programs, service, persistent journal and watchdog
sudo bash uninstall.sh --tudo   # also removes /etc/default/sentinela-pi
```

Logs in `~/sentinela_logs/` are **never** deleted by the uninstaller.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `ERRO: rode com sudo` ("run with sudo") | Use `sudo bash install.sh` (with `bash`). |
| `ERRO: o servico nao deve rodar como root` ("must not run as root") | You are logged in as root. `exit` and run as your user: `sudo bash install.sh`. |
| `Permission denied` when running from the USB stick | Copy to your home folder first (option C, step 4). |
| `nao consegui instalar python3-psutil` ("could not install") | No internet: use option C. |
| `sentinela-ao-vivo: command not found` | Close and reopen the Terminal. |
| Service is not `active` | `journalctl -u sentinela-pi -n 30` shows why. |
| Shutdown cause shows as "origem nao identificada" ("unknown origin") | The journal was not persistent. Don't use `--sem-journal`. |
| Wrong dates and `RELOGIO-NAO-SINC` alert | The board booted offline and the Pi 4 has no real-time clock. Dates fix themselves once internet is back. |
| The board reboots every ~40 min | That's not sentinela-pi: it's [ocioso-pi](https://github.com/AlexanderLemos/ocioso-pi), if installed. |
