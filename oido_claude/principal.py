"""Oído con Claude adentro de Home Assistant. El motor es oido.py; acá va lo propio de la app:
el permiso, los ambientes, los micrófonos y la pantalla."""
import hashlib, hmac, http.server, json, os, queue, re, secrets, socketserver, threading, time
import claude, oido

DATOS = os.environ.get("OIDO_DATOS", "/data")
INGRESO = "172.30.32.2"  # la puerta de Home Assistant: nadie más puede abrir la pantalla
TIPOS = {"aire": "climate", "luz": "light", "persiana": "cover"}
PROHIBIDAS = {"climate.hvac_ac_from_eremote", "climate.hvac_ac_from_eremote_2"}
PORTONES = {"door", "garage", "gate"}  # Home Assistant los mezcla con las persianas
NOMBRE = re.compile(r"[\w-]{1,40}")


def contexto(ambiente, frase):
    """¿Nombran otro de los ambientes configurados? Entonces no es para este."""
    n = oido.normalizar(frase)
    otros = {oido.normalizar(a) for a in oido.AMBIENTES} | {"pieza", "habitacion"}
    otros -= {oido.normalizar(ambiente)} | ({"pieza", "habitacion"} if ambiente in ("pieza", "habitación") else set())
    return any(re.search(rf"\b(?:del|al|en|en el|en la|de la) {re.escape(o)}\b", n) for o in otros)


class Casa(oido.Casa):
    def resolver(self, intencion, ambiente):
        if intencion in ("tengo_calor", "tengo_frio") and "aire" not in oido.AMBIENTES[ambiente]:
            return None
        return super().resolver(intencion, ambiente)

    def procesar(self, frase, ambiente="pieza"):
        if ambiente not in oido.AMBIENTES or contexto(ambiente, frase):
            return None
        return super().procesar(frase, ambiente)


def crear_claude():
    """La clave la escribe el dueño en la configuración de la app. No pasa por la pantalla ni por config.json."""
    try:
        with open(os.path.join(DATOS, "options.json"), encoding="utf-8") as f:
            op = json.load(f)
    except FileNotFoundError:
        op = {}
    return claude.Claude((op.get("clave_claude") or "").strip(), op.get("modelo") or claude.MODELOS[0],
                         op.get("preguntas_por_dia", 300))


class Oido:
    def __init__(self, token):
        self.archivo = os.path.join(DATOS, "config.json")
        self.token, self.candado = token, threading.RLock()
        self.estado, self.mensajes = "Cargando Whisper…", []
        self.conectados = {}  # micrófono -> cuántas conexiones tiene abiertas
        self.cola = queue.Queue()
        self.config = {"ambientes": {}, "microfonos": {}, "mic_local": "", "real": False,
                       "clave": secrets.token_hex(16)}
        try:
            with open(self.archivo, encoding="utf-8") as f:
                self.config.update(json.load(f))
        except FileNotFoundError:
            self.guardar()
        oido.PAUSA = os.path.join(DATOS, "pausa")
        oido.avisar = self.anotar
        oido.CLAUDE = crear_claude()
        self.casa = Casa(self.config["real"], token)
        self.aplicar()

    def anotar(self, mensaje):
        """Solo en memoria. Nunca a la salida: Home Assistant la guarda en disco."""
        self.mensajes = (self.mensajes + [mensaje.strip()])[-12:]

    def guardar(self):
        os.makedirs(DATOS, exist_ok=True)
        with open(self.archivo + ".nuevo", "w", encoding="utf-8") as f:
            json.dump(self.config, f, ensure_ascii=False)
        os.chmod(self.archivo + ".nuevo", 0o600)
        os.replace(self.archivo + ".nuevo", self.archivo)

    def aplicar(self):
        oido.AMBIENTES = {a: dict(x) for a, x in self.config["ambientes"].items()}
        if self.casa.real != self.config["real"]:
            # Una frase oída en modo prueba nunca se ejecuta de verdad: lo pendiente termina con la casa vieja.
            self.casa.real = False
            self.casa = Casa(self.config["real"], self.token)
            self.cola.put(oido.CAMBIAR)

    def aparatos(self):
        """Lo único que se ofrece para elegir. Cerraduras, válvulas, cámaras y portones no aparecen."""
        lista = {t: [] for t in TIPOS}
        for e in oido.pedir(f"{oido.HA}/api/states", cab=self.casa.cab, espera=10):
            tipo = next((t for t, d in TIPOS.items() if e["entity_id"].startswith(d + ".")), None)
            datos = e.get("attributes", {})
            if tipo and e["entity_id"] not in PROHIBIDAS and datos.get("device_class") not in PORTONES:
                lista[tipo].append({"id": e["entity_id"], "nombre": datos.get("friendly_name") or e["entity_id"]})
        return {t: sorted(x, key=lambda a: a["nombre"].lower()) for t, x in lista.items()}

    def cambiar(self, pedido):
        nueva = {k: pedido.get(k, self.config[k]) for k in ("ambientes", "microfonos", "mic_local", "real")}
        if "ambientes" in pedido:
            permitidos = {t: {a["id"] for a in x} for t, x in self.aparatos().items()}
            for nombre, aparatos in nueva["ambientes"].items():
                if not re.fullmatch(r"[\w ]{1,30}", nombre) or nombre != nombre.strip().lower():
                    raise ValueError("nombre de ambiente inválido")
                viejos = self.config["ambientes"].get(nombre, {})
                for tipo, entidad in aparatos.items():
                    if tipo not in TIPOS or entidad not in permitidos[tipo] and viejos.get(tipo) != entidad:
                        raise ValueError("ese aparato no se puede elegir")
        lugares = set(nueva["ambientes"]) | {""}
        # si borraron el ambiente, el micrófono queda sin asignar
        nueva["mic_local"] = nueva["mic_local"] if nueva["mic_local"] in lugares else ""
        nueva["microfonos"] = {m: a for m, a in nueva["microfonos"].items()
                               if NOMBRE.fullmatch(m) and a in lugares and a}
        if not isinstance(nueva["real"], bool):
            raise ValueError("valor inválido")
        with self.candado:
            self.config.update(nueva)
            self.guardar()
            self.aplicar()

    def ver(self):
        return {"estado": "En pausa" if oido.pausado() else self.estado, "pausa": oido.pausado(),
                "claude": oido.CLAUDE.estado,
                "mensajes": self.mensajes, "conectados": sorted(self.conectados), **self.config}

    # ---------- Trabajo de fondo ----------
    def trabajar(self):
        try:
            transcribir = oido.crear_transcriptor()
        except Exception as e:
            self.estado = f"No pude cargar Whisper ({type(e).__name__})"
            print(self.estado)
            return
        self.estado = "Escuchando"
        print("Listo.")
        while True:
            try:
                oido.atender(self.casa, transcribir, self.cola)
            except Exception as e:
                self.anotar(f"error: {type(e).__name__}")

    def microfono_local(self):
        """El que está enchufado a la caja. Cuál es se elige en la configuración de audio de la app."""
        while True:
            ambiente = self.config["mic_local"]
            if not ambiente:
                time.sleep(1)
                continue
            parar = threading.Event()

            def vigilar():
                while self.config["mic_local"] == ambiente and not parar.is_set():
                    time.sleep(0.5)
                parar.set()
            threading.Thread(target=vigilar, daemon=True).start()
            try:
                oido.microfono_local(None, ambiente, self.cola, parar)
            except Exception as e:
                parar.set()
                self.anotar(f"Sin micrófono USB ({type(e).__name__}), reintentando")
                time.sleep(10)


def servidor_microfonos(o, puerto=8765):
    """Puerta de los micrófonos WiFi. Oído manda un desafío + salto de línea. El micrófono contesta una línea:
    nombre, espacio, HMAC-SHA256(clave, "desafío nombre") en hexa. Después, audio crudo: 16 kHz, 16 bits, mono.
    El ambiente se elige en la pantalla. Hasta que lo elijas, lo que manda se descarta."""
    class Microfono(socketserver.StreamRequestHandler):
        timeout = 10

        def handle(self):
            try:
                desafio = secrets.token_hex(16)
                self.wfile.write(desafio.encode() + b"\n")
                nombre, _, firma = self.rfile.readline(200).decode("ascii").strip().partition(" ")
                buena = hmac.new(o.config["clave"].encode(), f"{desafio} {nombre}".encode(), hashlib.sha256)
                if not NOMBRE.fullmatch(nombre) or not hmac.compare_digest(firma, buena.hexdigest()):
                    return
            except (OSError, ValueError):
                return
            with o.candado:
                o.conectados[nombre] = o.conectados.get(nombre, 0) + 1
            try:
                self.viva = True
                while self.viva:
                    ambiente = o.config["microfonos"].get(nombre)
                    if ambiente:
                        oido.cortar(self.bloques(nombre, ambiente), ambiente, o.cola)
                    else:
                        self.viva = len(self.rfile.read(oido.BLOQUE)) == oido.BLOQUE
            except OSError:
                pass
            finally:
                with o.candado:
                    o.conectados[nombre] -= 1
                    if not o.conectados[nombre]:
                        del o.conectados[nombre]

        def bloques(self, nombre, ambiente):
            n, pausa = 0, oido.pausado()
            while o.config["microfonos"].get(nombre) == ambiente:
                b = self.rfile.read(oido.BLOQUE)
                if len(b) != oido.BLOQUE:
                    self.viva = False
                    return
                n += 1
                if n % 17 == 0:
                    pausa = oido.pausado()
                yield bytes(oido.BLOQUE) if pausa else b

    class Servidor(socketserver.ThreadingTCPServer):
        allow_reuse_address = daemon_threads = True
    return Servidor(("0.0.0.0", puerto), Microfono)


def servidor_pantalla(o, puerto=8099, permitido=INGRESO):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pagina.html"), "rb") as f:
        pagina = f.read()

    class Pantalla(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def contestar(self, codigo, cuerpo, tipo="application/json"):
            cuerpo = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo, ensure_ascii=False).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", tipo + "; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(cuerpo)

        def atender(self, que):
            if self.client_address[0] != permitido:
                return self.contestar(403, {"error": "Entrá desde Home Assistant."})
            try:
                self.contestar(*que())
            except ValueError as e:
                self.contestar(400, {"error": str(e)})
            except oido.ERRORES as e:
                self.contestar(502, {"error": f"Home Assistant no contestó ({type(e).__name__})."})

        def do_GET(self):
            ruta = self.path.split("?")[0].strip("/")
            self.atender(lambda: (200, pagina, "text/html") if not ruta else (200, o.ver()) if ruta == "ver"
                         else (200, o.aparatos()) if ruta == "aparatos" else (404, {"error": "no existe"}))

        def do_POST(self):
            def hacer():
                if self.headers.get("Content-Type") != "application/json":
                    raise ValueError("pedido inválido")
                pedido = json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 100_000)))
                if self.path.strip("/") == "pausa":
                    oido.pausar(0) if pedido["pausa"] else oido.seguir()
                else:
                    o.cambiar(pedido)
                return 200, o.ver()
            self.atender(hacer)
    return http.server.ThreadingHTTPServer(("0.0.0.0", puerto), Pantalla)


def main():
    if hasattr(os, "sched_setaffinity") and len(nucleos := os.sched_getaffinity(0)) >= 4:
        os.sched_setaffinity(0, nucleos - {min(nucleos)})  # un núcleo queda siempre para Home Assistant
    libres = min(8, len(os.sched_getaffinity(0)))
    os.environ["OMP_NUM_THREADS"] = str(libres)  # Whisper
    o = Oido(os.environ["SUPERVISOR_TOKEN"])
    print("Oído con Claude arrancó. Cargando Whisper…")
    for tarea in (o.trabajar, o.microfono_local, servidor_microfonos(o).serve_forever):
        threading.Thread(target=tarea, daemon=True).start()
    servidor_pantalla(o).serve_forever()


if __name__ == "__main__":
    main()
