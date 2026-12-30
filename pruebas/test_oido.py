import queue, time
import pytest
import oido


def uno(accion, ambiente="pieza", valor=0):
    return {"accion": accion, "ambiente": ambiente, "valor": valor}


@pytest.mark.parametrize("modo,frase,hace", [
    ("off", "uf, qué calor", ["aire_frio (pieza)"]), ("heat", "qué calor", ["aire_apagar (pieza)"]), ("cool", "qué calor", []),
    ("cool", "me congelé", ["aire_apagar (pieza)"]), ("off", "tengo frío", []), ("heat", "tengo frío", []),
    ("unavailable", "qué calor", []), ("unavailable", "tengo frío", [])])
def test_calor_y_frio(falso, modo, frase, hace):
    falso["modo"] = modo
    assert oido.Casa(True, "t").procesar(frase) == hace
    assert falso["modelo"] == 0


def test_manda_lo_justo_y_no_repite(falso, capsys):
    c = oido.Casa(True, "t")
    c.procesar("prendé el aire"); c.procesar("prendé el aire")
    assert falso["llamadas"] == [("/api/services/climate/set_hvac_mode", {"entity_id": "climate.pieza", "hvac_mode": "cool"})]
    assert falso["auth"] == {"Bearer t"} and capsys.readouterr().out == ""


def test_sin_real_no_toca_nada(falso):
    assert oido.Casa(False, "t").procesar("apagá la luz") == ["luz_apagar (pieza)"]
    assert falso["llamadas"] == []


@pytest.mark.parametrize("frase,accion", [
    ("bajá la luz", "luz_suave"), ("bajá un poco la luz", "luz_suave"), ("subime un poco la luz", "luz_fuerte"),
    ("bajame la persiana", "persiana_cerrar"), ("che, subí la persiana por favor", "persiana_abrir"),
    ("apagá la luz de la pieza", "luz_apagar")])
def test_lo_obvio_se_resuelve_en_casa(falso, frase, accion):
    assert oido.Casa(True, "t").procesar(frase) == [f"{accion} (pieza)"]
    assert falso["modelo"] == 0


@pytest.mark.parametrize("frase", [
    "¿prende la luz?", "apagué la luz y me fui", "no prendas el aire", "la persiana", "Bácala persiana", "prendé la luz del living",
    "ayer hizo calor", "poné el aire en veintidós", "prendé el aire y bajá la persiana", "me gustaría que haya menos luz " * 6])
def test_todo_lo_demas_lo_interpreta_claude(falso, frase):
    assert oido.Casa(True, "t").procesar(frase) == []
    assert falso["modelo"] == 1 and falso["llamadas"] == []


def test_la_pieza_nombrada_desde_otro_ambiente_no_es_obvia():
    assert oido.obvio("apagá la luz de la pieza", "living") is None
    assert oido.obvio("apagá la luz de la pieza", "pieza") == "luz_apagar"


def test_varios_pedidos_con_valores_y_en_otro_ambiente(falso):
    falso["acciones"] = [uno("aire_frio"), uno("aire_temperatura", valor=22), uno("persiana_posicion"), uno("luz_nivel", "living", 40)]
    hizo = oido.Casa(True, "t").procesar("lo que sea")
    assert hizo == ["aire_frio (pieza)", "aire_temperatura 22 (pieza)", "persiana_posicion 0 (pieza)", "luz_nivel 40 (living)"]
    assert falso["llamadas"][1:] == [
        ("/api/services/climate/set_temperature", {"entity_id": "climate.pieza", "temperature": 22}),
        ("/api/services/cover/set_cover_position", {"entity_id": "cover.pieza", "position": 0}),
        ("/api/services/light/turn_on", {"entity_id": "light.living", "brightness_pct": 40})]


@pytest.mark.parametrize("malas", [
    [uno("abrir_cerradura")], [uno("luz_fuerte", "cocina")], [uno("aire_temperatura", valor=80)], [uno("luz_nivel", valor=0)],
    [uno("aire_temperatura", valor="22")], [uno("persiana_abrir", "living")], ["luz_fuerte"], "luz_fuerte", None, [{}]])
def test_claude_no_puede_salirse_de_la_lista(falso, malas):
    falso["acciones"] = malas
    assert oido.Casa(True, "t").procesar("algo raro") == [] and falso["llamadas"] == []


def test_tope_de_acciones_por_frase(falso):
    falso["acciones"] = [uno("luz_nivel", valor=n) for n in range(1, 30)]
    assert len(oido.Casa(True, "t").procesar("algo raro")) == oido.MAXIMO


def test_un_aparato_que_falla_no_frena_a_los_demas(falso):
    falso["falla"], falso["acciones"] = "cover.pieza", [uno("persiana_cerrar"), uno("luz_apagar")]
    c = oido.Casa(True, "t")
    assert c.procesar("me voy a dormir") == ["luz_apagar (pieza)"] and "HTTPError" in c.motivo


@pytest.mark.parametrize("real,frase,acciones,dice", [
    (True, "prendé la luz", [], "hice: luz_fuerte (pieza)"), (False, "prendé la luz", [], "haría: luz_fuerte (pieza)"),
    (True, "mañana voy al súper", [], "nada: Claude no lo tomó como un pedido"),
    (True, "menos luz", [uno("luz_nivel", valor=30)], "hice: luz_nivel 30 (pieza)")])
def test_siempre_cuenta_que_oyo_y_que_hizo(falso, monkeypatch, real, frase, acciones, dice):
    dichos, cola = [], queue.Queue()
    monkeypatch.setattr(oido, "avisar", dichos.append)
    falso["acciones"] = acciones
    cola.put((time.monotonic(), "pieza", b"")); cola.put(None)
    oido.atender(oido.Casa(real, "t"), lambda a: frase, cola)
    assert len(dichos) == 1 and dichos[0].startswith(f"“{frase}” → {dice} · ")


def test_claude_sabe_como_esta_todo_y_que_se_hizo_recien(falso):
    falso["estados"] = [{"entity_id": "climate.pieza", "state": "cool", "attributes": {"temperature": 24, "current_temperature": 27}},
                        {"entity_id": "light.pieza", "state": "on", "attributes": {"brightness": 128}},
                        {"entity_id": "lock.puerta", "state": "locked", "attributes": {}}]
    c = oido.Casa(True, "t")
    c.procesar("subí la luz"); c.procesar("un poco menos")
    texto = falso["pedidos"][0][0]["messages"][0]["content"]
    assert "aire cool en 24° (hace 27°)" in texto and "luz on al 50%" in texto and "luz_fuerte (pieza)" in texto
    assert "lock" not in texto and "climate.pieza" not in texto and texto.endswith("Frase: un poco menos")
    c.cuando -= 500
    c.procesar("un poco menos")
    assert "hiciste: nada" in falso["pedidos"][1][0]["messages"][0]["content"]


def test_la_ayuda_de_whisper_no_termina_en_un_verbo():
    assert oido.PALABRAS.split(", ")[-1] == "calefacción"


def test_los_ejemplos_usan_acciones_que_existen():
    for _, acciones in oido.EJEMPLOS:
        for a, v in acciones:
            assert a in oido.INTENCIONES and (a not in oido.CON_VALOR or oido.CON_VALOR[a][4] <= v <= oido.CON_VALOR[a][5])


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
    assert pedido["temperature"] == 0.0 and pedido["max_new_tokens"] <= 90
