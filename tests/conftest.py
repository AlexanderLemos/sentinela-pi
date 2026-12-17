import importlib.util
import os
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

RAIZ = Path(__file__).parent.parent


def carregar(nome, arquivo):
    loader = SourceFileLoader(nome, str(RAIZ / arquivo))
    spec = importlib.util.spec_from_loader(nome, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


@pytest.fixture
def sentinela(tmp_path, monkeypatch):
    monkeypatch.setenv('LOG_DIR', str(tmp_path))
    sys.modules.pop('sentinela', None)
    return carregar('sentinela', 'sentinela-pi.py')


@pytest.fixture
def logdir(tmp_path, monkeypatch):
    monkeypatch.setenv('LOG_DIR', str(tmp_path))
    return tmp_path


os.environ.setdefault('LOG_DIR', '/tmp/sentinela-testes')
