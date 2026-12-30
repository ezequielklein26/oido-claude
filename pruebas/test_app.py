import hashlib, hmac, http.client, json, socket, threading, time
import pytest
import oido, principal

ESTADOS = [{"entity_id": e, "attributes": {"friendly_name": e, **({"device_class": c} if c else {})}} for e, c in [
    ("climate.living", ""), ("climate.pieza", ""), ("climate.hvac_ac_from_eremote", ""), ("light.living", ""),
    ("cover.living", "shutter"), ("cover.porton", "garage"), ("lock.puerta", ""), ("valve.agua", ""), ("camera.patio", ""),
    ("switch.termo", "")]]
AMB = {"living": {"aire": "climate.living", "luz": "light.living"}, "pieza": {"aire": "climate.pieza"}, "baño": {}}


@pytest.fixture
def o(falso, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(principal, "DATOS", str(tmp_path))
    for cosa in ("AMBIENTES", "PAUSA", "avisar", "CLAUDE"):
        monkeypatch.setattr(oido, cosa, getattr(oido, cosa))
    real = oido.pedir
    monkeypatch.setattr(oido, "pedir", lambda url, *a, **k: ESTADOS if url.endswith("/api/states") else real(url, *a, **k))
    x = principal.Oido("permiso")
    x.falso = falso
    return x


def servir(s):
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


def esperar(cond):
    fin = time.monotonic() + 3
    while not cond():
        assert time.monotonic() < fin
        time.sleep(0.01)


def conectar(puerto, nombre, clave):
    s = socket.create_connection(("127.0.0.1", puerto), 3)
    desafio = s.makefile("rb").readline().decode().strip()
    s.sendall(f"{nombre} {hmac.new(clave.encode(), f'{desafio} {nombre}'.encode(), hashlib.sha256).hexdigest()}\n".encode())
    return s


def test_solo_ofrece_lo_permitido(o):
    ids = {a["id"] for x in o.aparatos().values() for a in x}
    assert ids == {"climate.living", "climate.pieza", "light.living", "cover.living"}


@pytest.mark.parametrize("malo", [{"luz": "lock.puerta"}, {"persiana": "cover.porton"}, {"cerradura": "lock.puerta"},
                                  {"aire": "climate.hvac_ac_from_eremote"}, {"aire": "light.living"}])
def test_rechaza_lo_prohibido(o, malo):
    with pytest.raises(ValueError):
        o.cambiar({"ambientes": {"living": malo}})
    assert o.config["ambientes"] == {}


def test_cada_ambiente_lo_suyo(o):
    o.cambiar({"ambientes": AMB})
    assert o.casa.procesar("qué calor", "living") == ["aire_frio (living)"] and o.falso["llamadas"] == []
    o.cambiar({"real": True})
    o.casa.ultima.clear()
    o.casa.procesar("qué calor", "living")
    assert o.falso["llamadas"][-1][1]["entity_id"] == "climate.living"
    assert o.falso["auth"] == {"Bearer permiso"}
    assert o.casa.procesar("qué calor", "baño") == []
    assert o.casa.procesar("apagá la luz de la pieza", "living") == []
    assert o.casa.procesar("apagá el aire de la pieza", "pieza") == ["aire_apagar (pieza)"]
    assert o.casa.procesar("qué calor", "borrado") == []


def test_guarda_y_no_escribe_frases(o, tmp_path, capsys):
    o.cambiar({"ambientes": AMB})
    oido.avisar("oí (living): secreto")
    assert principal.Oido("permiso").config == o.config
    assert "secreto" not in capsys.readouterr().out
    assert not any("secreto" in p.read_text() or "permiso" in p.read_text() for p in tmp_path.rglob("*") if p.is_file())


def test_vincular_microfono(o, monkeypatch):
    llegaron = []
    monkeypatch.setattr(oido, "cortar", lambda bloques, amb, cola: [llegaron.append((amb, b)) for b in bloques])
    o.cambiar({"ambientes": AMB})
    puerto = servir(principal.servidor_microfonos(o, 0))
    malo = conectar(puerto, "intruso", "otra")
    assert malo.recv(1) == b"" and o.conectados == {}
    s = conectar(puerto, "esp32-1", o.config["clave"])
    esperar(lambda: "esp32-1" in o.conectados)
    s.sendall(b"a" * oido.BLOQUE)
    time.sleep(0.1)
    assert llegaron == []  # sin asignar no se escucha
    o.cambiar({"microfonos": {"esp32-1": "living"}})
    s.sendall(b"b" * oido.BLOQUE * 2)
    esperar(lambda: llegaron and llegaron[-1] == ("living", b"b" * oido.BLOQUE))
    o.cambiar({"microfonos": {"esp32-1": "pieza"}})
    s.sendall(b"c" * oido.BLOQUE * 3)
    esperar(lambda: llegaron[-1] == ("pieza", b"c" * oido.BLOQUE))
    s.close()
    esperar(lambda: o.conectados == {})


def test_pantalla(o):
    puerto = servir(principal.servidor_pantalla(o, 0, "127.0.0.1"))

    def ir(metodo, ruta, d=None, tipo="application/json"):
        c = http.client.HTTPConnection("127.0.0.1", puerto, timeout=3)
        c.request(metodo, ruta, None if d is None else json.dumps(d), {"Content-Type": tipo})
        r = c.getresponse()
        return r.status, r.read()
    assert ir("GET", "/")[0] == 200
    assert ir("POST", "/cambiar", {"ambientes": AMB})[0] == 200
    assert ir("POST", "/cambiar", {"ambientes": {"x": {"luz": "lock.puerta"}}})[0] == 400
    assert ir("POST", "/cambiar", {"real": True}, "text/plain")[0] == 400 and o.config["real"] is False
    ir("POST", "/pausa", {"pausa": True})
    v = json.loads(ir("GET", "/ver")[1])
    assert v["pausa"] and v["ambientes"] == AMB and "permiso" not in json.dumps(v)
    ajeno = servir(principal.servidor_pantalla(o, 0))
    c = http.client.HTTPConnection("127.0.0.1", ajeno, timeout=3)
    c.request("GET", "/ver")
    assert c.getresponse().status == 403


def test_lo_oido_en_prueba_no_se_ejecuta(o, monkeypatch):
    o.cambiar({"ambientes": AMB})
    pensando, seguir = threading.Event(), threading.Event()

    def interpretar(*a):
        pensando.set()
        seguir.wait(3)
        return [("aire_frio", "living", None)]
    monkeypatch.setattr(oido, "preguntar_claude", interpretar)
    hilo = threading.Thread(target=o.casa.procesar, args=("algo", "living"))
    hilo.start()
    pensando.wait(3)
    o.cambiar({"real": True})
    seguir.set()
    hilo.join()
    assert o.falso["llamadas"] == [] and o.casa.real
    o.casa.procesar("algo", "living")
    assert len(o.falso["llamadas"]) == 1


def test_la_clave_de_claude_no_llega_a_la_pantalla_ni_a_config(o, tmp_path, capsys):
    assert "Falta la clave" in o.ver()["claude"]
    (tmp_path / "options.json").write_text(json.dumps({"clave_claude": " sk-secreta ", "modelo": "claude-haiku-5-5",
                                                       "preguntas_por_dia": 7}))
    x = principal.Oido("permiso")
    assert oido.CLAUDE.cliente.api_key == "sk-secreta"
    assert (oido.CLAUDE.modelo, oido.CLAUDE.tope) == ("claude-haiku-5-5", 7)
    x.cambiar({"ambientes": AMB})
    assert "sk-secreta" not in json.dumps(x.ver()) + (tmp_path / "config.json").read_text() + capsys.readouterr().out
