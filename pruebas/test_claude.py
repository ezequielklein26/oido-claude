import logging, socket, time
import pytest
import claude, oido

DUDOSA = "no aguanto más este horno"
CALOR = {"accion": "tengo_calor", "ambiente": "pieza", "valor": 0}
LUZ = {"accion": "luz_fuerte", "ambiente": "pieza", "valor": 0}


def preguntar(frase=DUDOSA):
    return oido.preguntar_claude(frase, "pieza")


def test_manda_solo_el_texto_con_la_lista_cerrada(falso):
    falso["acciones"] = [CALOR]
    assert preguntar() == [("tengo_calor", "pieza", None)]
    d, cab = falso["pedidos"][0]
    assert d["model"] == "claude-opus-5-6" and len(d["messages"]) == 1 and d["messages"][0]["content"].endswith(DUDOSA)
    assert d["output_config"]["effort"] == "low"
    esquema = d["output_config"]["format"]["schema"]
    accion = esquema["properties"]["acciones"]["items"]
    assert accion["properties"]["accion"]["enum"] == oido.INTENCIONES and accion["additionalProperties"] is False
    assert accion["properties"]["ambiente"]["enum"] == ["living", "pieza"]
    assert d["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert d["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in str(cab)
    assert "temperature" not in d and "thinking" not in d


def test_haiku_va_sin_respaldo(falso):
    c = claude.Claude("k", "claude-haiku-5-5", base_url=falso["url"])
    c.preguntar(DUDOSA, "s", {})
    d, _ = falso["pedidos"][0]
    assert d["model"] == "claude-haiku-5-5" and "fallbacks" not in d


def test_lo_obvio_no_sale_de_casa(falso):
    for frase in ("prendé la luz", "qué calor", "apagá el aire"):
        oido.Casa(True, "t").procesar(frase)
    assert falso["pedidos"] == []


@pytest.mark.parametrize("cambio,dice", [
    ({"codigo": 401}, "clave"), ({"codigo": 403}, "clave"), ({"codigo": 429}, "limitando"), ({"codigo": 400}, "400"),
    ({"codigo": 529}, "529"), ({"stop": "refusal"}, "sirva"), ({"stop": "max_tokens"}, "sirva"),
    ({"stop": "schema_enforcement_failed"}, "sirva"), ({"texto": "{"}, "sirva"), ({"texto": ""}, "sirva")])
def test_si_algo_falla_no_hace_nada_y_avisa_sin_la_frase(falso, capsys, cambio, dice):
    falso["acciones"] = [LUZ]
    falso.update(cambio)
    assert oido.Casa(True, "t").procesar(DUDOSA) == []
    assert falso["llamadas"] == [] and dice in oido.CLAUDE.estado
    assert "horno" not in oido.CLAUDE.estado + capsys.readouterr().out


def test_sin_internet_lo_obvio_sigue_andando(falso, monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        cerrado = s.getsockname()[1]
    monkeypatch.setattr(oido, "CLAUDE", claude.Claude("k", base_url=f"http://127.0.0.1:{cerrado}"))
    casa = oido.Casa(True, "t")
    assert casa.procesar(DUDOSA) == [] and "sin internet" in oido.CLAUDE.estado
    assert casa.procesar("prendé la luz") == ["luz_fuerte (pieza)"]


def test_sin_clave(falso, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ajena")
    monkeypatch.setattr(oido, "CLAUDE", claude.Claude(""))
    assert preguntar() == [] and "Falta la clave" in oido.CLAUDE.estado
    assert falso["pedidos"] == []


def test_sin_clave_la_pantalla_dice_por_que_no_hizo_nada(falso, monkeypatch):
    monkeypatch.setattr(oido, "CLAUDE", claude.Claude(""))
    c = oido.Casa(True, "t")
    assert c.procesar(DUDOSA) == [] and "Falta la clave" in c.motivo


def test_tope_por_dia(falso, monkeypatch):
    monkeypatch.setattr(oido, "CLAUDE", claude.Claude("k", tope=2, base_url=falso["url"]))
    for _ in range(4):
        preguntar()
    assert len(falso["pedidos"]) == 2 and "tope" in oido.CLAUDE.estado
    monkeypatch.setattr(time, "strftime", lambda _: "2099-01-01")
    preguntar()
    assert len(falso["pedidos"]) == 3


def test_respuesta_tarde_no_hace_nada(falso, monkeypatch):
    monkeypatch.setattr(claude, "TARDE", -1)
    falso["acciones"] = [LUZ]
    assert preguntar() == [] and "tarde" in oido.CLAUDE.estado


def test_si_no_contesta_corta_a_tiempo(monkeypatch):
    with socket.socket() as s:  # acepta la conexión y no contesta nunca
        s.bind(("127.0.0.1", 0)); s.listen()
        c = claude.Claude("k", base_url=f"http://127.0.0.1:{s.getsockname()[1]}")
        t = time.monotonic()
        assert c.preguntar(DUDOSA, "s", {}) is None
        assert time.monotonic() - t < 12


def test_la_libreria_no_registra_las_frases(falso, caplog):
    caplog.set_level(logging.DEBUG)
    preguntar()
    assert "horno" not in caplog.text
