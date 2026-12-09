"""Configurazione comune dei test. Nessun test usa la rete: i dati sono simulati."""
import os
import socket
import sys
import tempfile

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RADICE)

# Lo stato e il registro dei test vanno in una cartella temporanea, mai in /data.
os.environ.setdefault("STATO_PATH", os.path.join(tempfile.mkdtemp(), "stato.json"))

import pytest  # noqa: E402


def _porta_libera():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def carica_main(nome="main_test"):
    """Carica una copia nuova di main.py (senza avviare scheduler e ciclo: lo fa main()).
    Restituisce lo spazio dei nomi del modulo: monkeypatch.setitem cambia le sue variabili."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(nome, os.path.join(RADICE, "main.py"))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return vars(modulo)


@pytest.fixture(scope="session")
def bot():
    os.environ["PORT"] = str(_porta_libera())
    ns = carica_main()
    ns["avvia_server_salute"]()
    return ns
