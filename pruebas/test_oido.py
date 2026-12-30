import queue, time
import pytest
import oido


@pytest.mark.parametrize("modo,frase,accion", [
    ("off", "uf, qué calor", "aire_frio"), ("heat", "qué calor", "aire_apagar"), ("cool", "qué calor", None),
    ("cool", "me congelé", "aire_apagar"), ("off", "tengo frío", None), ("heat", "tengo frío", None),
    ("unavailable", "qué calor", None), ("unavailable", "tengo frío", None)])
def test_calor_y_frio(falso, modo, frase, accion):
    falso["modo"] = modo
    assert oido.Casa(True, "t").procesar(frase) == accion
    assert falso["modelo"] == 0


def test_manda_lo_justo_y_no_repite(falso, capsys):
    c = oido.Casa(True, "t")
    c.procesar("prendé el aire"); c.procesar("prendé el aire")
    assert falso["llamadas"] == [("/api/services/climate/set_hvac_mode",
                                  {"entity_id": "climate.pieza", "hvac_mode": "cool"})]
    assert falso["auth"] == {"Bearer t"}
    assert capsys.readouterr().out == "ok\n"


def test_sin_real_no_toca_nada(falso):
    assert oido.Casa(False, "t").procesar("apagá la luz") == "luz_apagar"
    assert falso["llamadas"] == []


def test_modelo_no_puede_inventar(falso):
    falso["intencion"] = "abrir_cerradura"
    assert oido.Casa(True, "t").procesar("algo raro") is None
    assert falso["llamadas"] == []


@pytest.mark.parametrize("frase", [
    "no prendas el aire", "no me apagues la luz", "dejá la luz como está", "abrí la puerta", "cerrá el agua",
    "prendé el aire del comedor", "ayer hizo calor", "mañana va a hacer calor", "bla " * 30])
def test_vetos(frase):
    assert oido.sin_modelo(frase) == "nada"


@pytest.mark.parametrize("frase", ["la persiana", "La persiana.", "persiana", "me la persiana", "un poco la luz",
                                   "che, el aire acondicionado", "la luz de la pieza", "la tira led por favor"])
def test_aparato_sin_verbo_no_hace_nada(falso, frase):
    falso["intencion"] = "persiana_abrir"  # aunque el modelo adivine
    assert oido.Casa(True, "t").procesar(frase) is None
    assert falso["modelo"] == 0 and falso["llamadas"] == []


@pytest.mark.parametrize("frase", ["un poco más de luz", "más luz", "la luz bajita"])
def test_pedido_sin_verbo_claro_sigue_yendo_al_modelo(frase):
    assert oido.sin_modelo(frase) is None


@pytest.mark.parametrize("frase,accion", [
    ("bajá la luz", "luz_suave"), ("bajá un poco la luz", "luz_suave"), ("bajame la luz un toque", "luz_suave"),
    ("subí la luz", "luz_fuerte"), ("subime un poco la luz", "luz_fuerte")])
def test_bajar_y_subir_la_luz_sin_modelo(falso, frase, accion):
    assert oido.Casa(True, "t").procesar(frase) == accion
    assert falso["modelo"] == 0


@pytest.mark.parametrize("dice,frase,accion", [
    ("persiana_abrir", "Bácala persiana", None), ("persiana_cerrar", "vaca la persiana", None),
    ("persiana_abrir", "bajame un toque la persiana", None),
    ("persiana_abrir", "levantame un toque la persiana", "persiana_abrir"),
    ("persiana_cerrar", "tapame la ventana con la persiana", "persiana_cerrar"),
    ("persiana_cerrar", "me da el sol en la cara", "persiana_cerrar")])
def test_el_modelo_no_adivina_el_sentido(falso, dice, frase, accion):
    falso["intencion"] = dice
    assert oido.Casa(True, "t").procesar(frase) == accion


def test_la_ayuda_de_whisper_no_termina_en_un_verbo():
    assert oido.PALABRAS.split(", ")[-1] == "calefacción"


@pytest.mark.parametrize("frase", ["¿prende la luz?", "apagué la luz y me fui", "me dijo prendé la luz",
                                   "qué calor esta mañana", "no aguanto el calor", "bajá el brillo"])
def test_lo_dudoso_va_al_modelo(frase):
    assert oido.sin_modelo(frase) is None


def test_solo_aparatos_permitidos():
    for amb in oido.AMBIENTES.values():
        for e in amb.values():
            assert e.split(".")[0] in ("climate", "light", "cover") and "hvac_ac" not in e


def test_corte_de_frases():
    s, v = b"s", b"v"
    es = lambda b: b == v
    assert list(oido.frases([s] * 200, es)) == []
    assert list(oido.frases([s] * 9 + [v] * 4 + [s] * 50, es)) == []
    assert len(list(oido.frases([s] * 9 + [v] * 30 + [s] * 30 + [v] * 30 + [s] * 30, es))) == 2


def test_pausa(falso):
    assert not oido.pausado()
    oido.pausar(0); assert oido.pausado()
    oido.seguir(); assert not oido.pausado()
    oido.pausar(0.0005); time.sleep(0.05); assert not oido.pausado()


def test_frase_vieja_se_descarta_y_error_no_muestra_la_frase(falso, capsys):
    c, cola = oido.Casa(True, "t"), queue.Queue()
    cola.put((time.monotonic() - 60, "pieza", b"")); cola.put(None)
    oido.atender(c, lambda a: "prendé la luz", cola)
    assert falso["llamadas"] == []
    def rompe(*a, **k): raise OSError("prendé la luz")
    c.procesar = rompe
    cola.put((time.monotonic(), "pieza", b"")); cola.put(None)
    oido.atender(c, lambda a: "prendé la luz", cola)
    assert "luz" not in capsys.readouterr().out


def test_whisper_no_reintenta(monkeypatch):
    import faster_whisper
    pedido = {}

    class Falso:
        def __init__(self, *a, **k): pass
        def transcribe(self, x, **k):
            pedido.update(k)
            return [], None
    monkeypatch.setattr(faster_whisper, "WhisperModel", Falso)
    assert oido.crear_transcriptor()(bytes(3200)) == ""
    assert pedido["temperature"] == 0.0 and pedido["max_new_tokens"] <= 60
