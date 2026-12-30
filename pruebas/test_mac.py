import http.client, sys, threading
from pathlib import Path
import numpy as np
import pytest
import oido
sys.path.insert(0, str(Path(__file__).parent.parent / "mac"))
import oido_mac


@pytest.fixture
def mac():
    s = oido_mac.servidor(lambda x: f"oí {len(x)}", "127.0.0.1", 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown(); s.server_close()


def test_usa_la_mac_y_si_se_cae_sigue_adentro(mac, capsys):
    t = oido.transcriptor_de_afuera(f"http://127.0.0.1:{mac.server_port}/", lambda a: "adentro")
    assert t(bytes(3200)) == "oí 1600" and oido.TRANSCRIBE == "Transcribe la Mac."
    assert "oí" not in capsys.readouterr().out  # muestra números, nunca el texto
    mac.shutdown(); mac.server_close()
    assert t(bytes(3200)) == "adentro" and "no contesta" in oido.TRANSCRIBE


def test_rechaza_pedidos_raros(mac):
    for ruta, cuerpo in (("/otra", b"ab"), ("/transcribir", b"abc"), ("/transcribir", b""), ("/transcribir", bytes(oido_mac.MAXIMO + 2))):
        c = http.client.HTTPConnection("127.0.0.1", mac.server_port, timeout=3)
        try:
            c.request("POST", ruta, cuerpo)
            assert c.getresponse().status == 400
        except (BrokenPipeError, ConnectionResetError):
            pass  # cortó antes de recibir todo


def test_calidad():
    assert "pico 0.50" in oido_mac.calidad(np.full(16000, .5, np.float32)) and "en cero 100%" in oido_mac.calidad(np.zeros(9, np.float32))
