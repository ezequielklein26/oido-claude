import http.server, json, sys, threading
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent / "oido_claude"))
import claude, oido


@pytest.fixture
def falso(monkeypatch, tmp_path):
    """Home Assistant y Claude simulados. A Claude se le habla con la librería de verdad."""
    est = {"modo": "off", "acciones": [], "estados": [], "llamadas": [], "auth": set(), "modelo": 0,
           "pedidos": [], "codigo": 200, "stop": "end_turn", "texto": None, "salida": {}}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def responder(self, d, codigo=200):
            b = json.dumps(d).encode()
            self.send_response(codigo); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b))); self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            est["auth"].add(self.headers["Authorization"])
            self.responder(est["estados"] if self.path == "/api/states" else {"state": est["modo"]})

        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path.startswith("/v1/messages"):
                est["modelo"] += 1
                est["pedidos"].append((d, dict(self.headers)))
                if est["codigo"] != 200:
                    return self.responder({"type": "error", "error": {"type": "x", "message": str(d["messages"])}}, est["codigo"])
                texto = est["texto"] if est["texto"] is not None else json.dumps({"acciones": est["acciones"]})
                return self.responder({
                    "id": "msg_1", "type": "message", "role": "assistant", "model": d["model"], "stop_reason": est["stop"],
                    "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
                    "content": [{"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": texto}]})
            if self.path == "/v1/responses":
                est["pedidos"].append((d, dict(self.headers)))
                if est["codigo"] != 200:
                    return self.responder({"error": {"message": str(d["input"])}}, est["codigo"])
                texto = est["texto"] if est["texto"] is not None else json.dumps({"acciones": est["acciones"]})
                return self.responder({"status": "completed", "output": [
                    {"type": "reasoning", "summary": []},
                    {"type": "message", "content": [{"type": "output_text", "text": texto}]}], **est["salida"]})
            est["auth"].add(self.headers["Authorization"])
            if est.get("falla") == d["entity_id"]:
                return self.responder({}, 500)
            est["llamadas"].append((self.path, d))
            self.responder([])
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    est["url"] = f"http://127.0.0.1:{s.server_port}"
    monkeypatch.setattr(oido, "HA", est["url"])
    monkeypatch.setattr(oido, "PAUSA", str(tmp_path / "pausa"))
    monkeypatch.setattr(oido, "AMBIENTES", {
        "pieza": {"aire": "climate.pieza", "luz": "light.pieza", "persiana": "cover.pieza"}, "living": {"luz": "light.living"}})
    monkeypatch.setattr(oido, "CLAUDE", claude.Claude("sk-prueba", base_url=est["url"]))
    yield est
    s.shutdown()
