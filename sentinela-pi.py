#!/usr/bin/env python3
"""sentinela-pi - monitoramento continuo da Raspberry Pi (Pi 4, Pi 5 e posteriores).

Leituras rapidas (a cada FAST_INTERVAL s): temperatura, frequencia e throttling, para
capturar picos. A cada INTERVAL s grava uma linha com tudo em:
  LOG_DIR/sentinela_<host>_<AAAA-MM-DD>.txt          leitura humana (colunas alinhadas)
  LOG_DIR/sentinela_<host>_<AAAA-MM-DD>.csv          dados para planilha (';' e decimal ',')
  LOG_DIR/sentinela_<host>_<AAAA-MM-DD>_eventos.csv  reinicios, quedas de rede, erros de disco...
  LOG_DIR/sentinela_<host>_<AAAA-MM-DD>_docker.csv   uso por container (se houver Docker)
  LOG_DIR/atual.txt                                 atalho para o .txt do dia (sentinela-ao-vivo)
Resumo por hora e por sessao no .txt. Logs com mais de RETENTION_DAYS dias sao apagados.
Configuracao: /etc/default/sentinela-pi.
"""
import csv
import glob
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import psutil

VERSION = '1.0.0'


def env(name, default, cast=str):
    raw = os.environ.get(name, '').strip()
    try:
        return cast(raw) if raw else cast(default)
    except ValueError:
        return cast(default)


INTERVAL = env('INTERVAL', 10, float)
FAST_INTERVAL = env('FAST_INTERVAL', 1, float)
LOG_DIR = Path(env('LOG_DIR', str(Path.home() / 'sentinela_logs')))
RETENTION_DAYS = env('RETENTION_DAYS', 30, int)
TEMP_ALERT = env('TEMP_ALERT', 80, float)
CPU_ALERT = env('CPU_ALERT', 90, float)
RAM_ALERT = env('RAM_ALERT', 90, float)
DISK_ALERT = env('DISK_ALERT', 90, float)
FONTE_MIN_V = env('FONTE_MIN_V', 4.8, float)
FAN_TEMP = env('FAN_TEMP', 60, float)
HEADER_EVERY = env('HEADER_EVERY', 60, int)
SYNC_SECONDS = env('SYNC_SECONDS', 10, float)
DOCKER_INTERVAL = env('DOCKER_INTERVAL', 60, float)
PMIC_INTERVAL = env('PMIC_INTERVAL', 60, float)
KERNEL_INTERVAL = env('KERNEL_INTERVAL', 60, float)
TOP_COOLDOWN = env('TOP_COOLDOWN', 60, float)
NET_IFACES = [i.strip() for i in env('NET_IFACES', '').split(',') if i.strip()]
VIRTUAL_PREFIXES = ('lo', 'docker', 'br-', 'veth', 'virbr', 'tun', 'tap', 'zt', 'tailscale', 'wg')

HOST = re.sub(r'[^A-Za-z0-9._-]', '_', socket.gethostname()) or 'pi'
STATE_FILE = LOG_DIR / '.estado.json'
LINK_FILE = LOG_DIR / 'atual.txt'
STOP = False

THROTTLE_NOW = {0: 'SUBTENSAO', 1: 'FREQ-LIMITADA', 2: 'THROTTLE', 3: 'LIMITE-TEMP'}
THROTTLE_SINCE = {16: 'subtensao', 17: 'freq limitada', 18: 'throttle', 19: 'limite temp'}
KERNEL_PATTERNS = re.compile(
    r'I/O error|EXT4-fs (?:error|warning)|Remounting filesystem read-only|Buffer I/O|'
    r'blk_update_request|mmc\d+:.*(?:error|timeout)|nvme.*(?:timeout|error|reset)|'
    r'[Uu]ndervoltage|over-?current', re.I)
DISK_KERNEL = re.compile(r'I/O|EXT4|read-only|blk_|mmc|nvme', re.I)


def on_signal(signum, frame):
    global STOP
    STOP = True


def log_err(msg):
    print(f'[sentinela-pi] {msg}', file=sys.stderr, flush=True)


def safe(fn, default=None):
    try:
        return fn()
    except Exception as exc:  # um sensor falhar nunca derruba o monitor
        log_err(f'falha em {getattr(fn, "__name__", "?")}: {type(exc).__name__}: {exc}')
        return default


def read(path, default=None):
    try:
        return Path(path).read_text().strip()
    except (OSError, ValueError):
        return default


def run(*cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ''


def vcgencmd(*args):
    return run('vcgencmd', *args)


def sd_notify(msg):
    """Avisa o systemd (Type=notify + WatchdogSec) sem dependencias externas."""
    addr = os.environ.get('NOTIFY_SOCKET')
    if not addr:
        return
    if addr.startswith('@'):
        addr = '\0' + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(addr)
            s.sendall(msg.encode())
    except OSError:
        pass


# ======================================================================= hardware

class Hardware:
    """Detecta o modelo e o que ele oferece (Pi 4, Pi 5, ventoinha, PMIC, SSD, RTC)."""

    def __init__(self):
        self.model = (read('/proc/device-tree/model', '') or '').strip('\x00 ') or 'desconhecido'
        self.cores = psutil.cpu_count() or 4
        fmin = read('/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_min_freq')
        fmax = read('/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq')
        self.freq_min = int(fmin) // 1000 if fmin and fmin.isdigit() else None
        self.freq_max = int(fmax) // 1000 if fmax and fmax.isdigit() else None
        self.fan_path = self._find_fan()
        self.pmic = self._pmic_ok()
        self.ssd_temp_path = self._find_hwmon_temp(('nvme', 'drivetemp'))
        self.has_vcgencmd = bool(vcgencmd('get_throttled'))
        rtc = read('/sys/class/rtc/rtc0/since_epoch')
        self.rtc_valid = bool(rtc and rtc.isdigit() and int(rtc) > 1735689600)  # > 2025-01-01
        self.has_rtc = Path('/sys/class/rtc/rtc0').exists()
        self.root_disk = self._root_disk()

    @staticmethod
    def _find_fan():
        for pattern in ('/sys/devices/platform/cooling_fan/hwmon/hwmon*/fan1_input',
                        '/sys/class/hwmon/hwmon*/fan1_input'):
            found = sorted(glob.glob(pattern))
            if found:
                return found[0]
        return None

    @staticmethod
    def _find_hwmon_temp(names):
        for d in sorted(glob.glob('/sys/class/hwmon/hwmon*')):
            if read(f'{d}/name', '') in names and Path(f'{d}/temp1_input').exists():
                return f'{d}/temp1_input'
        return None

    @staticmethod
    def _pmic_ok():
        return read_pmic_5v() is not None

    @staticmethod
    def _root_disk():
        for p in psutil.disk_partitions(all=False):
            if p.mountpoint == '/':
                dev = os.path.basename(p.device)
                try:
                    parent = Path(f'/sys/class/block/{dev}').resolve().parent.name
                    if parent != 'block' and Path(f'/sys/class/block/{parent}').exists():
                        return parent
                except OSError:
                    pass
                return dev
        return None

    def describe(self):
        extra = []
        if self.fan_path:
            extra.append('ventoinha')
        if self.pmic:
            extra.append('tensao da fonte (PMIC)')
        if self.ssd_temp_path:
            extra.append('temperatura do SSD')
        if self.has_rtc:
            extra.append('RTC ' + ('com hora valida' if self.rtc_valid else 'sem bateria/hora'))
        return ', '.join(extra) or 'nenhum sensor extra'


def read_temp():
    v = read('/sys/class/thermal/thermal_zone0/temp')
    if v and v.lstrip('-').isdigit():
        return int(v) / 1000
    m = re.search(r"temp=([\d.]+)", vcgencmd('measure_temp'))
    return float(m.group(1)) if m else None


def read_freq_mhz():
    m = re.search(r'=(\d+)', vcgencmd('measure_clock', 'arm'))
    if m:
        return int(m.group(1)) / 1e6
    v = read('/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq')
    return int(v) / 1000 if v and v.isdigit() else None


def read_throttled():
    m = re.search(r'=0x([0-9a-fA-F]+)', vcgencmd('get_throttled'))
    return int(m.group(1), 16) if m else None


def read_volt():
    m = re.search(r'=([\d.]+)V', vcgencmd('measure_volts', 'core'))
    return float(m.group(1)) if m else None


def read_pmic_5v():
    m = re.search(r'EXT5V_V\s+volt\(\d+\)=([\d.]+)V', vcgencmd('pmic_read_adc', 'EXT5V_V'))
    return float(m.group(1)) if m else None


def read_int_file(path, scale=1):
    v = read(path) if path else None
    return int(v) / scale if v and v.lstrip('-').isdigit() else None


def uptime_seconds():
    v = read('/proc/uptime')
    return float(v.split()[0]) if v else None


def boot_id():
    return read('/proc/sys/kernel/random/boot_id')


def clock_synced(hw):
    if Path('/run/systemd/timesync').exists():
        if Path('/run/systemd/timesync/synchronized').exists():
            return True
    elif run('timedatectl', 'show', '-p', 'NTPSynchronized', '--value') == 'yes':
        return True
    return hw.rtc_valid  # Pi 5 com bateria no RTC: hora confiavel mesmo sem internet


def net_ifaces():
    if NET_IFACES:
        return NET_IFACES
    return sorted(n for n in psutil.net_if_stats() if not n.startswith(VIRTUAL_PREFIXES))


def link_up(iface):
    return read(f'/sys/class/net/{iface}/carrier') == '1' and \
        read(f'/sys/class/net/{iface}/operstate') in ('up', 'unknown')


def wifi_info(iface):
    """(conectado, sinal_dbm, ssid) via nl80211 (iw); /proc/net/wireless esta obsoleto."""
    out = run('iw', 'dev', iface, 'link')
    if not out or out.startswith('Not connected'):
        return False, None, None
    sig = re.search(r'signal:\s*(-?\d+)', out)
    ssid = re.search(r'SSID:\s*(.+)', out)
    return True, int(sig.group(1)) if sig else None, ssid.group(1).strip() if ssid else None


def root_readonly():
    for line in (read('/proc/mounts', '') or '').splitlines():
        parts = line.split()
        if len(parts) > 3 and parts[1] == '/':
            return parts[3].split(',')[0] == 'ro'
    return False


def ip_summary(ifaces):
    out = []
    addrs = psutil.net_if_addrs()
    for i in ifaces:
        for a in addrs.get(i, []):
            if a.family == socket.AF_INET:
                out.append(f'{i}={a.address}')
    return ', '.join(out) or 'sem IP'


# ======================================================================= docker

class Docker:
    """Uso de CPU/RAM por container lendo o cgroup (leve, sem 'docker stats')."""

    def __init__(self, cores):
        self.cores = cores
        self.prev = {}
        self.prev_t = None
        self.names = {}

    def _names(self):
        try:
            conn = http.client.HTTPConnection('localhost', timeout=3)
            conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn.sock.settimeout(3)
            conn.sock.connect('/var/run/docker.sock')
            conn.request('GET', '/containers/json')
            data = json.loads(conn.getresponse().read())
            conn.close()
            return {c['Id']: c['Names'][0].lstrip('/') for c in data}
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            return {}

    def sample(self):
        scopes = glob.glob('/sys/fs/cgroup/system.slice/docker-*.scope')
        if not scopes:
            return []
        now = time.monotonic()
        dt = now - self.prev_t if self.prev_t else None
        self.prev_t = now
        cur, rows = {}, []
        for scope in scopes:
            cid = scope.rsplit('docker-', 1)[1][:-6]
            m = re.search(r'usage_usec (\d+)', read(f'{scope}/cpu.stat', '') or '')
            if not m:
                continue
            usage = int(m.group(1))
            cur[cid] = usage
            rss = 0
            for pid in (read(f'{scope}/cgroup.procs', '') or '').split():
                try:
                    rss += psutil.Process(int(pid)).memory_info().rss
                except (psutil.Error, ValueError):
                    pass
            cpu = None
            if dt and cid in self.prev and usage >= self.prev[cid]:
                cpu = (usage - self.prev[cid]) / 1e6 / dt / self.cores * 100
            if cid not in self.names:
                self.names.update(self._names())
            rows.append((self.names.get(cid, cid[:12]), cpu, rss / 1048576))
        self.prev = cur
        return rows


# ======================================================================= coleta

class Collector:
    def __init__(self, hw):
        self.hw = hw
        psutil.cpu_percent(percpu=True)
        self.prev_t = time.monotonic()
        self.prev_net = {}
        per = safe(lambda: psutil.net_io_counters(pernic=True, nowrap=True), {})
        for i in safe(net_ifaces, []):
            if i in per:
                self.prev_net[i] = (per[i].bytes_recv, per[i].bytes_sent)
        self.prev_disk = self._disk()
        self.links = {}
        self.had_network = False
        self.sticky = None
        self.pmic_v = None
        self.pmic_t = 0
        self.synced = None
        self._reset_fast()

    def _reset_fast(self):
        self.f_temp_max = None
        self.f_freq_min = None
        self.f_thr_or = 0
        self.f_thr_seconds = 0.0
        self.f_new_sticky = []
        self.f_last = (None, None, None)

    def fast_tick(self, dt):
        """Leitura rapida: pega picos de temperatura e quedas de frequencia entre as linhas."""
        temp = safe(read_temp)
        freq = safe(read_freq_mhz)
        thr = safe(read_throttled)
        if temp is not None:
            self.f_temp_max = temp if self.f_temp_max is None else max(self.f_temp_max, temp)
        if freq is not None:
            self.f_freq_min = freq if self.f_freq_min is None else min(self.f_freq_min, freq)
        if thr is not None:
            now_bits = thr & 0xF
            self.f_thr_or |= now_bits
            if now_bits:
                self.f_thr_seconds += dt
            sticky = (thr >> 16) & 0xF
            if self.sticky is not None and sticky & ~self.sticky:
                new = sticky & ~self.sticky
                self.f_new_sticky += [n for b, n in THROTTLE_SINCE.items() if new & (1 << (b - 16))]
            self.sticky = sticky
        self.f_last = (temp, freq, thr)

    def _disk(self):
        c = psutil.disk_io_counters(perdisk=True, nowrap=True).get(self.hw.root_disk)
        return (c.read_bytes, c.write_bytes) if c else (None, None)

    @staticmethod
    def _rate(cur, prev, dt):
        if cur is None or prev is None or dt <= 0 or cur < prev:
            return None
        return (cur - prev) / dt

    def sample(self, events):
        now_t = time.monotonic()
        dt = now_t - self.prev_t
        self.prev_t = now_t
        s = {'dt': dt, 'ts': datetime.now().astimezone()}

        cores = safe(lambda: psutil.cpu_percent(percpu=True), [])
        s['cores'] = cores
        s['cpu'] = sum(cores) / len(cores) if cores else None
        s['load'] = safe(os.getloadavg, (None, None, None))

        temp, freq, thr = self.f_last
        s['temp'], s['freq'] = temp, freq
        s['temp_max'] = self.f_temp_max if self.f_temp_max is not None else temp
        s['freq_min'] = self.f_freq_min if self.f_freq_min is not None else freq
        s['thr'] = thr
        s['thr_or'] = self.f_thr_or
        s['thr_s'] = self.f_thr_seconds
        new_sticky = self.f_new_sticky
        self._reset_fast()

        s['volt'] = safe(read_volt)
        s['uptime'] = safe(uptime_seconds)
        s['fan'] = read_int_file(self.hw.fan_path)
        s['ssd_temp'] = read_int_file(self.hw.ssd_temp_path, 1000)
        if self.hw.pmic and (now_t - self.pmic_t >= PMIC_INTERVAL or self.pmic_v is None):
            self.pmic_v = safe(read_pmic_5v)
            self.pmic_t = now_t
        s['fonte'] = self.pmic_v if self.hw.pmic else None

        vm = safe(psutil.virtual_memory)
        s['ram_used'] = (vm.total - vm.available) if vm else None
        s['ram_total'] = vm.total if vm else None
        s['ram_pct'] = vm.percent if vm else None
        sw = safe(psutil.swap_memory)
        s['swap_used'] = sw.used if sw else None
        s['swap_pct'] = sw.percent if sw else None
        du = safe(lambda: psutil.disk_usage('/'))
        s['disk_used'] = du.used if du else None
        s['disk_total'] = du.total if du else None
        s['disk_pct'] = du.percent if du else None
        s['disk_ro'] = safe(root_readonly, False)

        rd, wr = safe(self._disk, (None, None))
        s['rd_s'] = self._rate(rd, self.prev_disk[0], dt)
        s['wr_s'] = self._rate(wr, self.prev_disk[1], dt)
        self.prev_disk = (rd, wr)

        # rede: interfaces re-detectadas a cada leitura (adaptador USB ligado depois)
        ifaces = safe(net_ifaces, [])
        per = safe(lambda: psutil.net_io_counters(pernic=True, nowrap=True), {})
        rx_s = tx_s = 0.0
        rx_tot = tx_tot = 0
        any_rate = False
        for i in ifaces:
            c = per.get(i)
            if not c:
                continue
            rx_tot += c.bytes_recv
            tx_tot += c.bytes_sent
            prev = self.prev_net.get(i)
            if prev:
                r1, t1 = self._rate(c.bytes_recv, prev[0], dt), self._rate(c.bytes_sent, prev[1], dt)
                if r1 is not None and t1 is not None:
                    rx_s += r1
                    tx_s += t1
                    any_rate = True
            self.prev_net[i] = (c.bytes_recv, c.bytes_sent)
        s['rx_s'] = rx_s if any_rate else None
        s['tx_s'] = tx_s if any_rate else None
        s['rx_total'], s['tx_total'] = rx_tot, tx_tot
        s['ifaces'] = ifaces

        link_events = []
        up_any = False
        for i in ifaces:
            up = link_up(i)
            up_any = up_any or up
            if i in self.links and self.links[i] != up:
                link_events.append((i, up))
            self.links[i] = up
        for i in list(self.links):
            if i not in ifaces:
                link_events.append((i, None))
                del self.links[i]
        self.had_network = self.had_network or up_any

        wl = next((i for i in ifaces if i.startswith('wl')), None)
        s['wifi_conn'], s['wifi_dbm'], s['wifi_ssid'] = wifi_info(wl) if wl else (None, None, None)

        synced = clock_synced(self.hw)
        if self.synced is False and synced:
            events.append(('RELOGIO', 'relogio sincronizado (hora agora confiavel)'))
        self.synced = synced
        s['clock_ok'] = synced

        alerts = []
        alerts += [n for b, n in THROTTLE_NOW.items() if s['thr_or'] & (1 << b)]
        if new_sticky:
            alerts.append('THROTTLE-OCORREU')
            events.append(('THROTTLE', 'ocorreu desde a ultima leitura: ' + ', '.join(new_sticky)))
        if s['temp_max'] is not None and s['temp_max'] >= TEMP_ALERT:
            alerts.append('TEMP-ALTA')
        if s['cpu'] is not None and s['cpu'] >= CPU_ALERT:
            alerts.append('CPU-ALTA')
        if s['ram_pct'] is not None and s['ram_pct'] >= RAM_ALERT:
            alerts.append('RAM-ALTA')
        if s['disk_pct'] is not None and s['disk_pct'] >= DISK_ALERT:
            alerts.append('DISCO-CHEIO')
        if s['disk_ro']:
            alerts.append('DISCO-SOMENTE-LEITURA')
        if self.hw.fan_path and s['fan'] == 0 and (s['temp_max'] or 0) >= FAN_TEMP:
            alerts.append('FAN-PARADA')
        if s['fonte'] is not None and s['fonte'] < FONTE_MIN_V:
            alerts.append('FONTE-BAIXA')
        for i, up in link_events:
            if up is None:
                events.append(('REDE', f'interface {i} removida'))
            else:
                events.append(('REDE', f'{i} {"conectou" if up else "DESCONECTOU"}'))
                if not up and i.startswith('wl'):
                    alerts.append('WIFI-CAIU')
        if self.had_network and not up_any:
            alerts.append('SEM-REDE')
        if not synced:
            alerts.append('RELOGIO-NAO-SINC')
        s['alerts'] = alerts
        return s


class KernelWatch:
    """Procura no log do kernel erros de disco/energia (cartao SD morrendo, SSD, fonte)."""

    def __init__(self):
        self.cursor = None
        out = run('journalctl', '-k', '-n', '0', '--show-cursor', '-q', '--no-pager')
        m = re.search(r'-- cursor: (\S+)', out)
        self.cursor = m.group(1) if m else None
        self.t = time.monotonic()

    def check(self):
        if self.cursor is None or time.monotonic() - self.t < KERNEL_INTERVAL:
            return []
        self.t = time.monotonic()
        out = run('journalctl', '-k', '--after-cursor', self.cursor, '--show-cursor', '-q',
                  '--no-pager', '-o', 'cat', timeout=10)
        found = []
        for line in out.splitlines():
            if line.startswith('-- cursor: '):
                self.cursor = line[11:].strip()
            elif KERNEL_PATTERNS.search(line):
                found.append(line.strip()[:160])
        return found


def top_processes():
    """Mede 1 s de CPU de cada processo e devolve os 3 maiores em CPU e em RAM."""
    procs = {}
    for p in psutil.process_iter(['name']):
        try:
            procs[p.pid] = (p, p.info['name'], sum(p.cpu_times()[:2]))
        except psutil.Error:
            pass
    time.sleep(1.0)
    rows = []
    for pid, (p, name, t0) in procs.items():
        try:
            rows.append((name, pid, (sum(p.cpu_times()[:2]) - t0) * 100, p.memory_info().rss))
        except psutil.Error:
            pass
    by_cpu = sorted(rows, key=lambda r: -r[2])[:3]
    by_ram = [r for r in sorted(rows, key=lambda r: -r[3]) if r not in by_cpu][:2]
    return ' | '.join(f'{n}[{pid}] {c:.0f}% CPU {human_bytes(m)}' for n, pid, c, m in by_cpu + by_ram)


# ======================================================================= formatacao

def human_bytes(n):
    if n is None:
        return '-'
    for unit in ('B', 'K', 'M', 'G', 'T'):
        if abs(n) < 1024 or unit == 'T':
            return f'{n:.0f}{unit}' if unit == 'B' else f'{n:.1f}{unit}'
        n /= 1024


def fmt_uptime(sec):
    if sec is None:
        return '-'
    sec = int(sec)
    d, sec = divmod(sec, 86400)
    h, sec = divmod(sec, 3600)
    m, sec = divmod(sec, 60)
    return f'{d}d {h:02d}:{m:02d}:{sec:02d}'


def num(v, fmt='{:.1f}'):
    return '-' if v is None else fmt.format(v)


def build_txt_cols(hw):
    cols = [('DATA/HORA', 19), ('UPTIME', 12), ('CPU%', 5), ('FREQ', 5), ('F.MIN', 5),
            ('TEMP', 6), ('T.MAX', 6)]
    if hw.fan_path:
        cols.append(('FAN', 5))
    if hw.pmic:
        cols.append(('FONTE', 6))
    if hw.ssd_temp_path:
        cols.append(('SSD', 6))
    cols += [('RAM USADA', 13), ('RAM%', 5), ('SWAP%', 5), ('DISCO%', 6), ('LEIT/s', 7),
             ('ESCR/s', 7), ('REDE RX/s', 9), ('REDE TX/s', 9), ('WIFI', 7), ('ESTADO', 0)]
    return cols


def txt_row(cols, values):
    return '  '.join(v.ljust(w) if w else v for (_, w), v in zip(cols, values)).rstrip()


def txt_values(hw, s):
    ram = '-' if s['ram_used'] is None else f"{human_bytes(s['ram_used'])}/{human_bytes(s['ram_total'])}"
    if s['wifi_conn'] is None:
        wifi = '-'
    elif not s['wifi_conn']:
        wifi = 'OFF'
    else:
        wifi = num(s['wifi_dbm'], '{:.0f}dBm')
    vals = [s['ts'].strftime('%Y-%m-%d %H:%M:%S'), fmt_uptime(s['uptime']), num(s['cpu']),
            num(s['freq'], '{:.0f}'), num(s['freq_min'], '{:.0f}'),
            num(s['temp'], '{:.1f}C'), num(s['temp_max'], '{:.1f}C')]
    if hw.fan_path:
        vals.append(num(s['fan'], '{:.0f}'))
    if hw.pmic:
        vals.append(num(s['fonte'], '{:.2f}V'))
    if hw.ssd_temp_path:
        vals.append(num(s['ssd_temp'], '{:.0f}C'))
    vals += [ram, num(s['ram_pct']), num(s['swap_pct']), num(s['disk_pct']),
             human_bytes(s['rd_s']), human_bytes(s['wr_s']), human_bytes(s['rx_s']),
             human_bytes(s['tx_s']), wifi, ' '.join(s['alerts']) or 'OK']
    return vals


def csv_fields(hw):
    cores = [f'cpu{i}_pct' for i in range(hw.cores)]
    return (['host', 'data_hora', 'fuso', 'uptime_s', 'cpu_pct', *cores, 'load_1m', 'load_5m',
             'load_15m', 'freq_mhz', 'freq_min_mhz', 'temp_c', 'temp_max_c', 'volt_core_v',
             'throttled_hex', 'throttle_s', 'fan_rpm', 'fonte_v', 'ssd_temp_c', 'ram_usada_mb',
             'ram_total_mb', 'ram_pct', 'swap_usada_mb', 'swap_pct', 'disco_usado_gb',
             'disco_total_gb', 'disco_pct', 'disco_leitura_kbs', 'disco_escrita_kbs',
             'rede_rx_kbs', 'rede_tx_kbs', 'rede_rx_total_mb', 'rede_tx_total_mb', 'wifi_dbm',
             'wifi_conectado', 'relogio_sinc', 'estado'])


def r(v, nd=1, div=1):
    return '' if v is None else round(v / div, nd)


def csv_values(hw, s):
    cores = list(s['cores']) + [None] * (hw.cores - len(s['cores']))
    mb, gb = 1024 ** 2, 1024 ** 3
    ts = s['ts']
    return [HOST, ts.strftime('%Y-%m-%d %H:%M:%S'), ts.strftime('%z')[:3] + ':' + ts.strftime('%z')[3:],
            r(s['uptime'], 0), r(s['cpu']), *(r(c) for c in cores[:hw.cores]),
            *(r(x, 2) for x in s['load']), r(s['freq'], 0), r(s['freq_min'], 0), r(s['temp']),
            r(s['temp_max']), r(s['volt'], 4), '' if s['thr'] is None else hex(s['thr']),
            r(s['thr_s'], 0), r(s['fan'], 0), r(s['fonte'], 3), r(s['ssd_temp']),
            r(s['ram_used'], 1, mb), r(s['ram_total'], 1, mb), r(s['ram_pct']),
            r(s['swap_used'], 1, mb), r(s['swap_pct']), r(s['disk_used'], 2, gb),
            r(s['disk_total'], 2, gb), r(s['disk_pct']), r(s['rd_s'], 1, 1024),
            r(s['wr_s'], 1, 1024), r(s['rx_s'], 1, 1024), r(s['tx_s'], 1, 1024),
            r(s['rx_total'], 1, mb), r(s['tx_total'], 1, mb),
            '' if s['wifi_dbm'] is None else s['wifi_dbm'],
            '' if s['wifi_conn'] is None else int(s['wifi_conn']), int(bool(s['clock_ok'])),
            ' '.join(s['alerts']) or 'OK']


def br(values):
    """Decimal com virgula para o Excel em portugues."""
    return [str(v).replace('.', ',') if isinstance(v, float) else v for v in values]


# ======================================================================= resumos

class Stats:
    """Acumula min/media/max para o resumo da hora e da sessao."""

    KEYS = ('cpu', 'temp_max', 'freq_min', 'ram_pct', 'swap_pct', 'wifi_dbm', 'fan', 'fonte')

    def __init__(self, title):
        self.title = title
        self.n = 0
        self.vals = {k: [] for k in self.KEYS}
        self.bytes = {'rx': 0.0, 'tx': 0.0, 'rd': 0.0, 'wr': 0.0}
        self.thr_s = 0.0
        self.alerts = {}
        self.docker = {}
        self.first = self.last = None

    def add(self, s):
        self.n += 1
        self.first = self.first or s['ts']
        self.last = s['ts']
        for k in self.KEYS:
            if s.get(k) is not None:
                self.vals[k].append(s[k])
        for k, src in (('rx', 'rx_s'), ('tx', 'tx_s'), ('rd', 'rd_s'), ('wr', 'wr_s')):
            if s.get(src) is not None:
                self.bytes[k] += s[src] * s['dt']
        self.thr_s += s.get('thr_s') or 0
        for a in s['alerts']:
            self.alerts[a] = self.alerts.get(a, 0) + 1

    def add_docker(self, rows):
        for name, cpu, ram in rows:
            d = self.docker.setdefault(name, {'cpu': [], 'ram': 0.0})
            if cpu is not None:
                d['cpu'].append(cpu)
            d['ram'] = max(d['ram'], ram)

    def render(self, partial=False):
        def mma(k, unit='', fmt='{:.1f}'):
            v = self.vals[k]
            if not v:
                return '-'
            return (f'min {fmt.format(min(v))}{unit} | media {fmt.format(sum(v) / len(v))}{unit}'
                    f' | max {fmt.format(max(v))}{unit}')
        tag = ' (PARCIAL)' if partial else ''
        start = self.first.strftime('%d/%m %H:%M:%S') if self.first else '-'
        end = self.last.strftime('%d/%m %H:%M:%S') if self.last else '-'
        al = ', '.join(f'{k} x{v}' for k, v in sorted(self.alerts.items())) or 'nenhum'
        lines = ['', f'===== {self.title}{tag}  ({start} a {end}, {self.n} leituras) =====',
                 f'  CPU uso ........ {mma("cpu", "%")}',
                 f'  Freq. minima ... {mma("freq_min", " MHz", "{:.0f}")}',
                 f'  Temp. maxima ... {mma("temp_max", " C")}',
                 f'  Throttling ..... {self.thr_s:.0f} s com a CPU limitada']
        if self.vals['fan']:
            lines.append(f'  Ventoinha ...... {mma("fan", " rpm", "{:.0f}")}')
        if self.vals['fonte']:
            lines.append(f'  Fonte 5V ....... {mma("fonte", " V", "{:.2f}")}')
        lines += [f'  RAM ............ {mma("ram_pct", "%")}',
                  f'  Swap ........... {mma("swap_pct", "%")}',
                  f'  Wi-Fi sinal .... {mma("wifi_dbm", " dBm", "{:.0f}")}',
                  f'  Rede ........... recebido {human_bytes(self.bytes["rx"])} | '
                  f'enviado {human_bytes(self.bytes["tx"])}',
                  f'  Disco .......... lido {human_bytes(self.bytes["rd"])} | '
                  f'escrito {human_bytes(self.bytes["wr"])}',
                  f'  Alertas ........ {al}']
        if self.docker:
            top = sorted(self.docker.items(),
                         key=lambda kv: -(sum(kv[1]['cpu']) / len(kv[1]['cpu']) if kv[1]['cpu'] else 0))
            parts = []
            for name, d in top[:5]:
                avg = sum(d['cpu']) / len(d['cpu']) if d['cpu'] else 0
                parts.append(f'{name} {avg:.1f}% CPU / {d["ram"]:.0f}M')
            lines.append(f'  Docker (top) ... {" | ".join(parts)}')
        lines += ['=' * 78, '']
        return '\n'.join(lines)


# ======================================================================= arquivos

def day_files(day, suffix=''):
    return LOG_DIR / f'sentinela_{HOST}_{day}{suffix}'


class DailyLog:
    def __init__(self, hw):
        self.hw = hw
        self.cols = build_txt_cols(hw)
        self.fields = csv_fields(hw)
        self.day = None
        self.txt = self.csv_f = self.csv_w = None
        self.lines_since_header = HEADER_EVERY
        self.last_sync = 0.0
        self.dirty = False

    def ensure(self, ts):
        """Abre os arquivos do dia. Retorna True somente quando o DIA mudou."""
        day = ts.strftime('%Y-%m-%d')
        if day == self.day and self.txt:
            return False
        new_day = self.day is not None and day != self.day
        self.close()
        self.day = day
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        txt_path = day_files(day, '.txt')
        csv_path = self._csv_path(day)
        new_csv = not csv_path.exists() or csv_path.stat().st_size == 0
        self.txt = open(txt_path, 'a', encoding='utf-8')
        self.csv_f = open(csv_path, 'a', encoding='utf-8', newline='')
        self.csv_w = csv.writer(self.csv_f, delimiter=';')
        if new_csv:
            self.csv_w.writerow(self.fields)
        self.lines_since_header = HEADER_EVERY
        self._link(txt_path)
        return new_day

    def _csv_path(self, day):
        """Se o formato das colunas mudou (atualizacao/outro modelo), comeca um arquivo novo."""
        header = ';'.join(self.fields)
        n = 1
        while True:
            p = day_files(day, '.csv' if n == 1 else f'_{n}.csv')
            if not p.exists() or p.stat().st_size == 0:
                return p
            with open(p, encoding='utf-8') as f:
                if f.readline().rstrip('\r\n') == header:
                    return p
            n += 1

    @staticmethod
    def _link(target):
        tmp = LOG_DIR / '.atual.tmp'
        try:
            if tmp.is_symlink() or tmp.exists():
                tmp.unlink()
            tmp.symlink_to(target.name)
            os.replace(tmp, LINK_FILE)
        except OSError as exc:
            log_err(f'falha ao atualizar atual.txt: {exc}')

    def note(self, text, header_after=True):
        """Texto livre no .txt. Blocos grandes (resumos) forcam o cabecalho de novo;
        avisos curtos de evento nao."""
        if self.txt is None:
            self.ensure(datetime.now())
        self.txt.write(text + '\n')
        if header_after:
            self.lines_since_header = HEADER_EVERY
        self.sync(force=True)

    def write(self, s):
        if self.lines_since_header >= HEADER_EVERY:
            self.txt.write(txt_row(self.cols, [t for t, _ in self.cols]) + '\n' + '-' * 175 + '\n')
            self.lines_since_header = 0
        self.txt.write(txt_row(self.cols, txt_values(self.hw, s)) + '\n')
        self.csv_w.writerow(br(csv_values(self.hw, s)))
        self.lines_since_header += 1
        self.dirty = True
        self.sync()

    def sync(self, force=False):
        now = time.monotonic()
        if not force and now - self.last_sync < SYNC_SECONDS:
            for f in (self.txt, self.csv_f):
                if f:
                    f.flush()
            return
        for f in (self.txt, self.csv_f):
            if f:
                f.flush()
                os.fsync(f.fileno())  # grava de fato no cartao (queda de energia)
        self.last_sync = now
        self.dirty = False

    def close(self):
        for f in (self.txt, self.csv_f):
            if f:
                try:
                    f.flush()
                    os.fsync(f.fileno())
                    f.close()
                except OSError:
                    pass
        self.txt = self.csv_f = self.csv_w = None


def append_csv(path, header, row):
    new = not path.exists() or path.stat().st_size == 0
    with open(path, 'a', encoding='utf-8', newline='') as f:
        w = csv.writer(f, delimiter=';')
        if new:
            w.writerow(header)
        w.writerow(br(row))


def write_event(kind, detail, ts=None):
    ts = ts or datetime.now()
    append_csv(day_files(ts.strftime('%Y-%m-%d'), '_eventos.csv'),
               ['host', 'data_hora', 'tipo', 'detalhe'],
               [HOST, ts.strftime('%Y-%m-%d %H:%M:%S'), kind, detail])


def cleanup_old(clock_ok):
    if not clock_ok:
        return  # com a hora errada nao apagamos nada (evita apagar logs validos)
    limit = (datetime.now() - timedelta(days=RETENTION_DAYS)).date()
    for p in LOG_DIR.glob('sentinela_*'):
        m = re.search(r'(\d{4}-\d{2}-\d{2})', p.name)
        if not m:
            continue
        try:
            day = datetime.strptime(m.group(1), '%Y-%m-%d').date()
        except ValueError:
            continue
        if day < limit:
            try:
                p.unlink()
            except OSError as exc:
                log_err(f'nao consegui apagar {p}: {exc}')


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(state):
    tmp = STATE_FILE.with_suffix('.tmp')
    try:
        tmp.write_text(json.dumps(state))
        with open(tmp) as f:
            os.fsync(f.fileno())
        os.replace(tmp, STATE_FILE)
    except OSError as exc:
        log_err(f'falha ao salvar estado: {exc}')


def last_rows_previous_boot():
    """Le do CSV as linhas da sessao anterior (ultimo trecho com uptime crescente)."""
    files = sorted((p for p in LOG_DIR.glob(f'sentinela_{HOST}_*.csv')
                    if not p.name.endswith(('_eventos.csv', '_docker.csv'))),
                   key=lambda p: p.stat().st_mtime)[-2:]
    rows = []
    for p in files:
        try:
            with open(p, encoding='utf-8') as f:
                rows += list(csv.DictReader(f, delimiter=';'))
        except (OSError, csv.Error):
            pass
    session = []
    prev_up = None
    for row in reversed(rows):
        try:
            up = float((row.get('uptime_s') or '').replace(',', '.'))
        except ValueError:
            continue
        if prev_up is not None and up > prev_up:
            break
        session.append(row)
        prev_up = up
    return list(reversed(session))


def stats_from_rows(rows, title):
    st = Stats(title)
    prev_ts = None

    def f(row, k):
        try:
            return float((row.get(k) or '').replace(',', '.'))
        except ValueError:
            return None
    for row in rows:
        try:
            ts = datetime.strptime(row['data_hora'], '%Y-%m-%d %H:%M:%S')
        except (KeyError, ValueError):
            continue
        dt = (ts - prev_ts).total_seconds() if prev_ts else INTERVAL
        prev_ts = ts

        def kb(k, row=row):
            return (f(row, k) or 0) * 1024
        st.add({'ts': ts, 'dt': dt, 'cpu': f(row, 'cpu_pct'), 'temp_max': f(row, 'temp_max_c'),
                'freq_min': f(row, 'freq_min_mhz'), 'ram_pct': f(row, 'ram_pct'),
                'swap_pct': f(row, 'swap_pct'), 'wifi_dbm': f(row, 'wifi_dbm'),
                'fan': f(row, 'fan_rpm'), 'fonte': f(row, 'fonte_v'),
                'rx_s': kb('rede_rx_kbs'), 'tx_s': kb('rede_tx_kbs'),
                'rd_s': kb('disco_leitura_kbs'), 'wr_s': kb('disco_escrita_kbs'),
                'thr_s': f(row, 'throttle_s'),
                'alerts': [a for a in (row.get('estado') or 'OK').split() if a != 'OK']})
    return st


# ------------------------------------------------ como a placa foi desligada / reiniciada
#
# Categorias gravadas no txt, no _eventos.csv ([categoria] no inicio do detalhe) e usadas no relatorio:
CAUSES = {
    'ocioso': ('REINICIO', 'Reinicio automatico do ocioso-pi (sem uso de teclado/mouse/leitor)'),
    'reinicio-terminal': ('REINICIO', 'Reiniciada pelo terminal'),
    'reinicio-sistema': ('REINICIO', 'Reiniciada pelo menu da tela (ou comando sem sudo)'),
    'desligamento-terminal': ('DESLIGAMENTO', 'Desligada pelo terminal'),
    'desligamento-sistema': ('DESLIGAMENTO', 'Desligada pelo menu Desligar da tela (ou comando sem sudo)'),
    'encerrada': ('REINICIO', 'Desligada/reiniciada normalmente (origem nao identificada)'),
    'queda-energia': ('DESLIGAMENTO', 'QUEDA DE ENERGIA ou tomada puxada (desligou sem encerrar)'),
    'travamento': ('REINICIO', 'TRAVOU e foi reiniciada pelo watchdog (a energia nao caiu)'),
    'sem-encerramento': ('DESLIGAMENTO', 'Desligou SEM ENCERRAR: queda de energia, tomada puxada ou travamento'),
}
# a placa ficou realmente desligada (nao foi so um reinicio)
REAL_OFF = {'desligamento-terminal', 'desligamento-sistema', 'queda-energia', 'sem-encerramento'}
SUDO_POWER = re.compile(r'COMMAND=(?:\S*/)?(?:(reboot|poweroff|halt|shutdown)\b.*|'
                        r'systemctl\s+(?:--\S+\s+)*(reboot|poweroff|halt|kexec)\b.*|'
                        r'(?:tel)?init\s+([06])\b.*)')
AUTO_REPORT = env('RELATORIO_DIARIO', 1, int)
OCIOSO_UNIT = env('OCIOSO_UNIT', 'ocioso-pi')  # servico de reinicio por inatividade (opcional)


def journal(boot, *args, timeout=10):
    """Linhas (epoch, mensagem) do journal de um boot ('0' = atual, '-1' = anterior)."""
    out = run('journalctl', '-b', boot, '-q', '--no-pager', '-o', 'short-unix', *args, timeout=timeout)
    lines = []
    for line in out.splitlines():
        ts, _, msg = line.partition(' ')
        try:
            lines.append((float(ts), msg))
        except ValueError:
            pass
    return lines


def power_on_reset(hw):
    """Pi 4: registrador de reset do firmware. True = boot a frio (a energia tinha caido/sido ligada),
    False = reset a quente (reboot ou watchdog, energia continuou), None = nao da para saber."""
    if 'Pi 4' not in hw.model and 'Pi 400' not in hw.model and 'Compute Module 4' not in hw.model:
        return None
    try:
        with open('/proc/device-tree/chosen/bootloader/rsts', 'rb') as f:
            rsts = int.from_bytes(f.read(4), 'big')
    except OSError:
        return None
    if rsts & 0x1000:   # PM_RSTS_HADPOR: power-on reset
        return True
    if rsts & 0x20:     # PM_RSTS_HADWRF: reset completo pelo watchdog (reboot de software ou travamento)
        return False
    return None


def how_stopped(boot, since_s=None):
    """Le o journal do boot e descobre se ele terminou num reinicio ou desligamento, e quem pediu.
    Devolve {'tipo': 'reinicio'|'desligamento'|None, 'origem': 'ocioso'|'terminal'|'sistema'|None,
             'quem': texto, 'ts': epoch do pedido}."""
    extra = ['--since', f'-{since_s}s'] if since_s else []
    tipo, ts = None, None
    for t, msg in journal(boot, '_COMM=systemd-logind', '-n', '30', *extra):
        m = re.search(r'will (reboot|power ?off|halt)|System is (rebooting|powering down|halting)', msg)
        if m:
            word = m.group(1) or m.group(2)
            tipo, ts = ('reinicio' if word.startswith('reboot') else 'desligamento'), t
    if tipo is None and boot != '0':
        for t, msg in journal(boot, '_PID=1', '-n', '400', *extra):
            m = re.search(r'Reached target (reboot|poweroff|halt|kexec)\.target', msg)
            if m:
                tipo, ts = ('reinicio' if m.group(1) in ('reboot', 'kexec') else 'desligamento'), t
    if tipo is None and boot == '0':  # durante o desligamento: o que o systemd esta executando
        jobs = run('systemctl', 'list-jobs', '--no-legend', '--no-pager')
        if re.search(r'\b(reboot|kexec)\.target', jobs):
            tipo = 'reinicio'
        elif re.search(r'\b(poweroff|halt)\.target', jobs):
            tipo = 'desligamento'
    ref = ts or time.time()
    info = {'tipo': tipo, 'origem': None, 'quem': '', 'ts': ts}
    for t, msg in journal(boot, '-u', OCIOSO_UNIT, '-n', '5', *extra):
        if 'reiniciando' in msg and ref - 600 <= t <= ref + 60:
            info.update(origem='ocioso', tipo=tipo or 'reinicio', quem=msg.split(': ', 1)[-1].strip())
            return info
    for t, msg in reversed(journal(boot, '_COMM=sudo', '-n', '300', *extra)):
        m = SUDO_POWER.search(msg)
        if re.search(r'password|NOT in sudoers|not allowed', msg):
            continue  # sudo que falhou nao desligou nada
        if m and ref - 900 <= t <= ref + 60:
            cmd = m.group(0)[len('COMMAND='):].strip()
            who = re.search(r'sudo\[\d+\]:\s*([^\s:]+)\s*:', msg)
            user = who.group(1) if who else '?'
            tty = re.search(r'TTY=(\S+)', msg)
            info['origem'] = 'terminal'
            info['quem'] = f'"sudo {cmd}" por {user}' + (f' em {tty.group(1)}' if tty else '')
            if tipo is None:
                word = next(g for g in m.groups() if g)
                info['tipo'] = 'reinicio' if word in ('reboot', 'kexec', '6') or ' -r' in cmd else 'desligamento'
            return info
    if tipo:
        info['origem'] = 'sistema'
    return info


def classify_previous_end(hw, prev):
    """Na volta da placa: categoria (chave de CAUSES) e texto de como o boot anterior terminou."""
    info = how_stopped('-1')
    cold = power_on_reset(hw)
    if info['origem'] == 'ocioso':
        cat = 'ocioso'
    elif info['tipo'] or prev.get('clean_stop'):
        tipo = info['tipo'] or {True: 'desligamento', False: 'reinicio'}.get(cold)
        if tipo is None:
            cat = 'encerrada'
        else:
            cat = f'{tipo}-{"terminal" if info["origem"] == "terminal" else "sistema"}'
    else:
        cat = {True: 'queda-energia', False: 'travamento'}.get(cold, 'sem-encerramento')
    text = CAUSES[cat][1] + (f' ({info["quem"]})' if info['quem'] and cat != 'ocioso' else '')
    return cat, text


def describe_stop_now():
    """No encerramento do monitor durante o desligamento: texto para a linha SENTINELA ENCERRADO."""
    info = how_stopped('0', since_s=1800)
    if info['origem'] == 'ocioso':
        return CAUSES['ocioso'][1].lower()
    tipo = {'reinicio': 'reinicio', 'desligamento': 'desligamento'}.get(info['tipo'], 'desligamento/reinicio')
    origem = {'terminal': f'pelo terminal ({info["quem"]})',
              'sistema': 'pelo menu da tela ou comando sem sudo'}.get(info['origem'], 'do sistema')
    return f'{tipo} {origem}'


def fmt_dur(sec):
    sec = max(0, int(sec))
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f'{d}d {h}h {m:02d}min'
    return f'{h}h {m:02d}min' if h else (f'{m}min {s:02d}s' if m else f'{s}s')


def parse_dt(s):
    try:
        return datetime.strptime(s, '%Y-%m-%d %H:%M:%S')
    except (TypeError, ValueError):
        return None


def start_daily_reports(include_today=False):
    """Gera em segundo plano os relatorios diarios que faltam (um HTML por dia)."""
    if not AUTO_REPORT:
        return
    exe = Path(__file__).with_name('sentinela-relatorio')
    if not exe.exists():
        exe = Path('/usr/local/bin/sentinela-relatorio')
    cmd = ['nice', '-n', '15', sys.executable, str(exe), '--pendentes'] + (['--incluir-hoje'] if include_today else [])
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError as exc:
        log_err(f'nao consegui gerar os relatorios diarios: {exc}')


# ======================================================================= principal

def session_banner(hw, col, prev, bid):
    now = datetime.now()
    up = uptime_seconds() or 0
    boot = now - timedelta(seconds=up)
    ifaces = net_ifaces()
    L = ['', '#' * 110,
         f'# SENTINELA-PI v{VERSION} INICIADO em {now:%Y-%m-%d %H:%M:%S}  |  host: {HOST}',
         f'# {hw.model}  |  {hw.cores} nucleos  |  CPU {hw.freq_min}-{hw.freq_max} MHz  |  '
         f'ligada desde {boot:%Y-%m-%d %H:%M:%S}',
         f'# leitura rapida a cada {FAST_INTERVAL:g}s, linha a cada {INTERVAL:g}s  |  '
         f'disco: {hw.root_disk}  |  logs por {RETENTION_DAYS} dias  |  extras: {hw.describe()}',
         f'# rede: {", ".join(ifaces) or "-"} ({ip_summary(ifaces)})']
    events = []
    reconstructed = None
    stop = None
    if prev.get('boot_id') and prev.get('boot_id') != bid:
        last = prev.get('last_ts') or '?'
        cat, cause = safe(lambda: classify_previous_end(hw, prev), None) or (
            ('encerrada', CAUSES['encerrada'][1]) if prev.get('clean_stop') else
            ('sem-encerramento', CAUSES['sem-encerramento'][1]))
        kind = CAUSES[cat][0]
        stopped = prev.get('clean_stop') or prev.get('last_ts')
        t_stop = parse_dt(stopped)
        downtime = f'parada {fmt_dur((boot - t_stop).total_seconds())}' if t_stop and boot > t_stop else ''
        word = 'DESLIGADA' if kind == 'DESLIGAMENTO' else 'REINICIADA'
        L.append(f'# >>> {word}! Como: {cause}.')
        L.append(f'# >>> Parou em {stopped or "?"}  |  ligou em {boot:%Y-%m-%d %H:%M:%S}'
                 + (f'  |  {downtime}' if downtime else ''))
        if not prev.get('clean_stop'):
            L.append(f'# >>> O sentinela-pi NAO foi encerrado: ultima leitura gravada {last}')
        events.append((kind, f'[{cat}] {cause} | parou {stopped or "?"} | ligou {boot:%Y-%m-%d %H:%M:%S}'
                             + (f' | {downtime}' if downtime else '')))
        stop = {'cat': cat, 'stopped': stopped}
        if not prev.get('clean_stop'):
            rows = last_rows_previous_boot()
            if rows:
                reconstructed = stats_from_rows(rows, 'RESUMO DA SESSAO ANTERIOR (reconstruido do CSV)')
    elif prev.get('boot_id') == bid:
        if prev.get('clean_stop'):
            L.append(f'# (servico reiniciado sem reboot; parada normal em {prev["clean_stop"]})')
        else:
            L.append(f'# >>> SERVICO REINICIADO APOS FALHA (sem reboot). Ultima leitura: {prev.get("last_ts", "?")}')
            events.append(('SERVICO', 'monitor reiniciado apos falha'))
    else:
        L.append('# primeira execucao do monitor nesta pasta')
    if not clock_synced(hw):
        L.append('# ATENCAO: relogio AINDA NAO sincronizado - datas podem estar erradas ate a internet voltar')
    thr = read_throttled()
    if thr:
        since = [n for b, n in THROTTLE_SINCE.items() if thr & (1 << b)]
        if since:
            L.append(f'# ATENCAO: desde o boot ja ocorreu: {", ".join(since)} (throttled={hex(thr)})')
    L.append('#' * 110)
    return '\n'.join(L), events, reconstructed, stop


def last_logged_ts():
    files = sorted((p for p in LOG_DIR.glob(f'sentinela_{HOST}_*.csv')
                    if not p.name.endswith(('_eventos.csv', '_docker.csv'))),
                   key=lambda p: p.stat().st_mtime)
    if not files:
        return None
    try:
        with open(files[-1], 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4096))
            lines = f.read().decode('utf-8', 'replace').strip().splitlines()
        return lines[-1].split(';')[1] if lines and not lines[-1].startswith('host') else None
    except (OSError, IndexError):
        return None


def system_stopping():
    return run('systemctl', 'is-system-running') == 'stopping'


def main():
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    hw = Hardware()
    col = Collector(hw)
    kern = KernelWatch()
    docker = Docker(hw.cores)
    log = DailyLog(hw)
    bid = boot_id()

    prev = load_state()
    prev['last_ts'] = last_logged_ts()
    banner, boot_events, reconstructed, stop = session_banner(hw, col, prev, bid)
    # placa realmente desligada (nao so reiniciada): o relatorio do dia em que desligou sai ja na volta
    real_off = bool(stop and stop['cat'] in REAL_OFF)
    save_state({'boot_id': bid, 'started': f'{datetime.now():%Y-%m-%d %H:%M:%S}', 'version': VERSION})
    log.ensure(datetime.now())
    if reconstructed and reconstructed.n:
        log.note(reconstructed.render())
    log.note(banner)
    for kind, detail in boot_events + [('INICIO', f'sentinela-pi v{VERSION} iniciado')]:
        write_event(kind, detail)
    # depois do evento gravado, para o relatorio ja mostrar como a placa parou
    start_daily_reports(include_today=real_off)
    cleanup_old(clock_synced(hw))
    sd_notify('READY=1')
    log_err(f'v{VERSION} iniciado ({hw.model}), gravando em {LOG_DIR}')

    hour = None
    session = Stats('RESUMO DA SESSAO (desde que o monitor iniciou)')
    last_top = {}
    docker_t = 0.0
    next_sample = time.monotonic() + INTERVAL
    next_fast = time.monotonic()
    last_fast = time.monotonic()
    last_wall, last_mono = time.time(), time.monotonic()

    while not STOP:
        now = time.monotonic()
        if now < next_fast:
            time.sleep(min(0.25, next_fast - now))
            continue
        sd_notify('WATCHDOG=1')
        col.fast_tick(now - last_fast)
        last_fast = now
        next_fast += FAST_INTERVAL
        if next_fast < time.monotonic():
            next_fast = time.monotonic() + FAST_INTERVAL
        if now < next_sample:
            continue
        next_sample += INTERVAL
        if next_sample < time.monotonic():
            next_sample = time.monotonic() + INTERVAL

        try:
            events = []
            s = col.sample(events)
            jump = (time.time() - last_wall) - (time.monotonic() - last_mono)
            last_wall, last_mono = time.time(), time.monotonic()
            if abs(jump) > max(30, INTERVAL * 3):
                events.append(('RELOGIO', f'hora do sistema mudou {jump:+.0f}s (sincronizacao/ajuste)'))

            for line in kern.check():
                events.append(('KERNEL', line))
                if DISK_KERNEL.search(line) and 'DISCO-ERRO' not in s['alerts']:
                    s['alerts'].append('DISCO-ERRO')

            hour_key = s['ts'].strftime('%Y-%m-%d %H:00')
            if hour and hour.key != hour_key:
                log.note(hour.render())
                hour = None
            if log.ensure(s['ts']):
                log.note(f'# --- novo dia {s["ts"]:%Y-%m-%d} (monitor em execucao, host {HOST}) ---')
                start_daily_reports()  # relatorio do dia que acabou de terminar
                cleanup_old(s['clock_ok'])
            if hour is None:
                hour = Stats(f'RESUMO DA HORA {hour_key}')
                hour.key = hour_key

            for kind, detail in events:
                log.note(f'# [{s["ts"]:%H:%M:%S}] EVENTO {kind}: {detail}', header_after=False)
                write_event(kind, detail, s['ts'])

            hour.add(s)
            session.add(s)
            log.write(s)

            # processos culpados (no maximo 1x por minuto por tipo de alerta)
            hot = [a for a in ('CPU-ALTA', 'RAM-ALTA', 'TEMP-ALTA') if a in s['alerts']
                   and time.monotonic() - last_top.get(a, -1e9) >= TOP_COOLDOWN]
            if hot:
                for a in hot:
                    last_top[a] = time.monotonic()
                tops = safe(top_processes, '')
                if tops:
                    log.note(f'#   -> processos no momento ({", ".join(hot)}; % de 1 nucleo): {tops}',
                             header_after=False)
                    write_event('PROCESSOS', f'{",".join(hot)}: {tops}', s['ts'])

            if DOCKER_INTERVAL > 0 and time.monotonic() - docker_t >= DOCKER_INTERVAL:
                docker_t = time.monotonic()
                rows = safe(docker.sample, [])
                if rows:
                    hour.add_docker(rows)
                    session.add_docker(rows)
                    path = day_files(s['ts'].strftime('%Y-%m-%d'), '_docker.csv')
                    for name, cpu, ram in rows:
                        append_csv(path, ['host', 'data_hora', 'container', 'cpu_pct_total', 'ram_mb'],
                                   [HOST, s['ts'].strftime('%Y-%m-%d %H:%M:%S'), name,
                                    r(cpu), r(ram)])
        except Exception as exc:  # nunca morrer por um erro pontual (ex.: disco cheio)
            log_err(f'erro no ciclo: {type(exc).__name__}: {exc}')
            log.close()  # sera reaberto na proxima leitura (sem gerar aviso de novo dia)

    # ---- encerramento limpo
    if system_stopping():
        reason = safe(describe_stop_now, 'desligamento/reinicio do sistema')
    else:
        reason = 'servico parado manualmente'
    try:
        if hour and hour.n:
            log.note(hour.render(partial=True))
        if session.n:
            log.note(session.render())
        log.note(f'# SENTINELA ENCERRADO em {datetime.now():%Y-%m-%d %H:%M:%S} ({reason})')
        write_event('FIM', f'sentinela-pi encerrado: {reason}')
    except Exception as exc:
        log_err(f'erro ao encerrar: {exc}')
    log.close()
    state = load_state()
    state.update({'clean_stop': f'{datetime.now():%Y-%m-%d %H:%M:%S}', 'stop_reason': reason})
    save_state(state)


if __name__ == '__main__':
    main()
