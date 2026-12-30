"""Transcribe para Oído con Claude usando la placa gráfica de la Mac. Recibe audio crudo (16 kHz, 16 bits, mono)
y devuelve texto. Solo atiende a las máquinas virtuales de esta Mac. No guarda ni muestra audio ni texto."""
import http.server, json, os, sys, threading, time
import numpy as np

DIRECCION = os.environ.get("OIDO_DIRECCION", "192.168.64.1")  # la red de UTM: desde afuera de la Mac no se llega
PUERTO = 8770
MODELO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "turbo.bin")
MAXIMO = 16000 * 2 * 15  # 15 segundos
# Lo que Whisper inventa cuando no hay voz.
INVENTOS = ("gracias por ver", "suscrib", "subtitulos", "subtítulos", "amara.org")


def calidad(x):
    """Cómo llegó el sonido, en números: para saber si se oye bajo, saturado o cortado."""
    pico, medio = float(np.abs(x).max(initial=0)), float(np.sqrt(np.mean(x ** 2))) if len(x) else 0.0
    ceros = float(np.mean(x == 0)) if len(x) else 0.0
    return f"{len(x) / 16000:.1f} s, pico {pico:.2f}, medio {medio:.3f}, en cero {ceros:.0%}"


def crear():
    from pywhispercpp.model import Model
    m = Model(MODELO, n_threads=4, print_progress=False, print_realtime=False, redirect_whispercpp_logs_to=None)
    candado = threading.Lock()

    def transcribir(x):
        pico = np.abs(x).max(initial=0)
        if pico < 0.003:
            return ""
        x = np.concatenate([x * min(0.7 / pico, 20), np.zeros(8000, np.float32)])
        with candado:  # sin frases de ejemplo como pista: Whisper las repite como si las hubiera oído
            s = m.transcribe(x, language="es", single_segment=True, no_context=True, temperature_inc=0.0, audio_ctx=768)
        texto = " ".join(a.text.strip() for a in s)
        return "" if any(i in texto.lower() for i in INVENTOS) else texto
    transcribir(np.random.default_rng(0).normal(0, .1, 16000).astype(np.float32))  # la primera vez tarda más
    return transcribir


def servidor(transcribir, direccion=DIRECCION, puerto=PUERTO):
    class Pedido(http.server.BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *a):
            pass

        def do_POST(self):
            largo = int(self.headers.get("Content-Length") or 0)
            if self.path != "/transcribir" or not 0 < largo <= MAXIMO or largo % 2:
                return self.send_error(400)
            t, x = time.monotonic(), np.frombuffer(self.rfile.read(largo), np.int16).astype(np.float32) / 32768
            cuerpo = json.dumps({"texto": transcribir(x)}).encode()
            print(f"{time.monotonic() - t:.2f} s | {calidad(x)}", flush=True)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
    return http.server.ThreadingHTTPServer((direccion, puerto), Pedido)


def main():
    transcribir = crear()
    while True:
        try:
            s = servidor(transcribir)
        except OSError:  # la red de UTM aparece recién cuando arranca una máquina
            time.sleep(5)
            continue
        print("Transcribiendo para Oído.", flush=True)
        s.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
