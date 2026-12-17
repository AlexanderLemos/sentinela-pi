"""O instalador valida tudo antes de mudar qualquer coisa (--simular nao precisa de root)."""
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).parent.parent


def simular(*args):
    return subprocess.run(['bash', str(RAIZ / 'install.sh'), '--simular', *args],
                          capture_output=True, text=True, check=False)


def test_simular_nao_altera_nada():
    r = simular()
    assert r.returncode == 0, r.stderr
    assert 'nada foi alterado' in r.stdout


@pytest.mark.parametrize('nome', ['x;rm -rf /', 'Maiuscula', '-comeca-com-hifen', 'a' * 64, 'com espaco', 'a/b'])
def test_hostname_invalido(nome):
    r = simular('--hostname', nome)
    assert r.returncode != 0 and 'invalido' in r.stderr


def test_hostname_valido():
    r = simular('--hostname', 'pi-portaria01')
    assert r.returncode == 0 and 'pi-portaria01' in r.stdout


def test_nao_aceita_root():
    r = simular('--usuario', 'root')
    assert r.returncode != 0 and 'root' in r.stderr


def test_docker_so_com_opcao():
    assert 'docker' not in simular().stdout.split('grupos:')[1].split(')')[0]
    assert 'equivalente a root' in simular('--com-docker').stdout


def test_opcao_desconhecida():
    assert simular('--nao-existe').returncode != 0
