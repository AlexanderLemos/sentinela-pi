"""Relatorio HTML por dia a partir de CSV sinteticos."""
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).parent.parent
HOST = 'pi-teste'
CAMPOS = ['host', 'data_hora', 'uptime_s', 'cpu_pct', 'temp_max_c', 'freq_min_mhz', 'ram_pct', 'estado']


def escrever_dia(logdir, dia, linhas, eventos=()):
    with open(logdir / f'sentinela_{HOST}_{dia}.csv', 'w', encoding='utf-8') as f:
        f.write(';'.join(CAMPOS) + '\n')
        for ts, up in linhas:
            f.write(f'{HOST};{ts:%Y-%m-%d %H:%M:%S};{up};12,5;55,0;1800;40,0;OK\n')
    with open(logdir / f'sentinela_{HOST}_{dia}_eventos.csv', 'w', encoding='utf-8') as f:
        f.write('host;data_hora;tipo;detalhe\n')
        for ts, tipo, det in eventos:
            f.write(f'{HOST};{ts:%Y-%m-%d %H:%M:%S};{tipo};{det}\n')


def rodar(logdir, *args):
    env = {'LOG_DIR': str(logdir), 'PATH': '/usr/bin:/bin'}
    r = subprocess.run([sys.executable, str(RAIZ / 'sentinela-relatorio'), '--host', HOST, *args],
                       capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 0, r.stderr
    return r.stdout


def gerar_dois_dias(logdir):
    d1 = datetime(2026, 1, 10, 8, 0, 0)
    linhas = [(d1 + timedelta(seconds=10 * i), 100 + 10 * i) for i in range(60)]
    # queda de energia as 08:10, volta as 08:20 (uptime recomeca)
    volta = d1 + timedelta(minutes=20)
    linhas += [(volta + timedelta(seconds=10 * i), 30 + 10 * i) for i in range(30)]
    det = (f'[queda-energia] QUEDA DE ENERGIA ou tomada puxada | parou {linhas[59][0]:%Y-%m-%d %H:%M:%S} '
           f'| ligou {volta - timedelta(seconds=30):%Y-%m-%d %H:%M:%S} | parada 9min')
    escrever_dia(logdir, '2026-01-10', linhas, [(volta, 'DESLIGAMENTO', det)])
    d2 = datetime(2026, 1, 11, 9, 0, 0)
    escrever_dia(logdir, '2026-01-11', [(d2 + timedelta(seconds=10 * i), 500 + 10 * i) for i in range(30)])


def test_um_arquivo_por_dia(logdir):
    gerar_dois_dias(logdir)
    out = rodar(logdir, '--de', '2026-01-10', '--ate', '2026-01-11')
    r1 = logdir / 'relatorios' / f'relatorio_{HOST}_2026-01-10.html'
    r2 = logdir / 'relatorios' / f'relatorio_{HOST}_2026-01-11.html'
    assert r1.exists() and r2.exists(), out
    h1 = r1.read_text(encoding='utf-8')
    assert 'QUEDA DE ENERGIA / tomada puxada' in h1
    assert '90 leituras' in h1
    assert 'QUEDA DE ENERGIA' not in r2.read_text(encoding='utf-8')


def test_pendentes_nao_refaz(logdir):
    gerar_dois_dias(logdir)
    assert '2026-01-10' in rodar(logdir, '--pendentes')
    assert 'Nenhum relatorio diario pendente' in rodar(logdir, '--pendentes')


def test_intervalo_de_horas(logdir):
    gerar_dois_dias(logdir)
    out = rodar(logdir, '--inicio', '2026-01-10 08:20', '--fim', '2026-01-10 09:00')
    assert '30 leituras' in out


def test_junto(logdir):
    gerar_dois_dias(logdir)
    assert '120 leituras' in rodar(logdir, '--de', '2026-01-10', '--ate', '2026-01-11', '--junto')


def test_html_escapa_texto(logdir):
    d = datetime(2026, 1, 12, 8, 0, 0)
    escrever_dia(logdir, '2026-01-12', [(d, 10), (d + timedelta(seconds=10), 20)],
                 [(d, 'KERNEL', '<script>alert(1)</script>')])
    rodar(logdir, '--de', '2026-01-12', '--ate', '2026-01-12')
    html = (logdir / 'relatorios' / f'relatorio_{HOST}_2026-01-12.html').read_text(encoding='utf-8')
    assert '<script>alert(1)</script>' not in html
    assert '&lt;script&gt;' in html
