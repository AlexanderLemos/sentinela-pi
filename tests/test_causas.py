"""Como a placa parou: journal simulado + registro de reset (frio/quente)."""
import time

import pytest

T = time.time()
CASOS = {
    'sudo poweroff': ({'_COMM=systemd-logind': [(T, 'systemd-logind[1]: The system will power off now!')],
                       '_COMM=sudo': [(T - 5, 'pi sudo[9]:     ana : TTY=pts/0 ; PWD=/home/ana ; USER=root ; '
                                              'COMMAND=/usr/sbin/poweroff')]},
                      'desligamento-terminal'),
    'sudo systemctl reboot': ({'_COMM=systemd-logind': [(T, 'The system will reboot now!')],
                               '_COMM=sudo': [(T - 5, 'pi sudo[9]: ana : TTY=pts/1 ; USER=root ; '
                                                      'COMMAND=/usr/bin/systemctl reboot')]},
                              'reinicio-terminal'),
    'menu desligar': ({'_COMM=systemd-logind': [(T, 'System is powering down.')]}, 'desligamento-sistema'),
    'so o target de reboot': ({'_PID=1': [(T, 'systemd[1]: Reached target reboot.target - System Reboot.')]},
                              'reinicio-sistema'),
    'ocioso-pi': ({'_COMM=systemd-logind': [(T, 'The system will reboot now!')],
                   'ocioso-pi': [(T - 1, 'python3[5]: 40.0 min sem atividade -> reiniciando')]}, 'ocioso'),
    'sudo com senha errada nao conta': ({'_COMM=systemd-logind': [(T, 'The system will reboot now!')],
                                         '_COMM=sudo': [(T - 5, 'pi sudo[9]: ana : 3 incorrect password attempts ; '
                                                                'COMMAND=/usr/sbin/reboot')]},
                                        'reinicio-sistema'),
    'sudo antigo (1 h antes) nao conta': ({'_COMM=systemd-logind': [(T, 'The system will reboot now!')],
                                           '_COMM=sudo': [(T - 3600, 'pi sudo[9]: ana : COMMAND=/usr/sbin/reboot')]},
                                          'reinicio-sistema'),
}


def journal_falso(linhas):
    def journal(boot, *args, **kw):
        chave = args[1] if args and args[0] == '-u' else (args[0] if args else '')
        return linhas.get(chave, [])
    return journal


class Placa:
    model = 'Raspberry Pi 4 Model B Rev 1.5'


@pytest.mark.parametrize('nome', list(CASOS))
def test_desligamento_ordenado(sentinela, monkeypatch, nome):
    linhas, esperado = CASOS[nome]
    monkeypatch.setattr(sentinela, 'journal', journal_falso(linhas))
    for frio in (True, False, None):
        monkeypatch.setattr(sentinela, 'power_on_reset', lambda hw, frio=frio: frio)
        for limpo in ({'clean_stop': 'x'}, {}):
            cat, texto = sentinela.classify_previous_end(Placa(), limpo)
            assert cat == esperado, (nome, frio, limpo)
            assert texto


def test_quem_pediu(sentinela, monkeypatch):
    monkeypatch.setattr(sentinela, 'journal', journal_falso(CASOS['sudo poweroff'][0]))
    _, texto = sentinela.classify_previous_end(Placa(), {'clean_stop': 'x'})
    assert '"sudo /usr/sbin/poweroff" por ana em pts/0' in texto


@pytest.mark.parametrize('frio,esperado', [(True, 'queda-energia'), (False, 'travamento'),
                                           (None, 'sem-encerramento')])
def test_sem_encerramento(sentinela, monkeypatch, frio, esperado):
    monkeypatch.setattr(sentinela, 'journal', journal_falso({}))
    monkeypatch.setattr(sentinela, 'power_on_reset', lambda hw: frio)
    assert sentinela.classify_previous_end(Placa(), {})[0] == esperado


def test_desligamento_real(sentinela):
    assert {'desligamento-terminal', 'desligamento-sistema', 'queda-energia'} <= sentinela.REAL_OFF
    assert 'ocioso' not in sentinela.REAL_OFF and 'travamento' not in sentinela.REAL_OFF
