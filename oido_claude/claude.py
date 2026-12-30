"""Le pregunta a Claude o a ChatGPT qué quiso decir una frase. Salen el texto y cómo están los aparatos elegidos:
nunca audio. Cualquier problema (sin clave, sin internet, tarde, respuesta rara) devuelve None, y Oído no toca nada."""
import http.client, json, logging, threading, time, urllib.error, urllib.request
import anthropic

TARDE = 8  # segundos: una respuesta más vieja que esto ya no sirve
# La librería puede registrar los pedidos, con la frase adentro. Acá no se registra nada.
for _n in ("anthropic", "httpx2", "httpcore2"):
    logging.getLogger(_n).setLevel(logging.CRITICAL)


class Falla(Exception):
    """Lo que se le muestra al dueño. Nunca lleva la frase ni el texto del error, que podría repetirla."""


class Interprete:
    NOMBRE, MODELOS = "", ()

    def __init__(self, clave, modelo=None, tope=300, falta=""):
        modelo = modelo or self.MODELOS[0]
        if modelo not in self.MODELOS:
            raise ValueError("modelo inválido")
        self.clave, self.modelo, self.tope = clave, modelo, tope
        self.dia, self.usadas, self.candado = None, 0, threading.Lock()
        self.estado = "Todavía no le pregunté nada." if clave else (
            falta or f"Falta la clave de {self.NOMBRE}: solo entiendo los pedidos obvios.")
        self.motivo = ""  # por qué la última pregunta terminó en nada

    def lugar(self):
        """Tope por día: con la tele prendida, las frases dudosas son muchas y cada una se paga."""
        with self.candado:
            hoy = time.strftime("%Y-%m-%d")
            if hoy != self.dia:
                self.dia, self.usadas = hoy, 0
            if self.usadas >= self.tope:
                return False
            self.usadas += 1
            return True

    def preguntar(self, frase, sistema, formato):
        r = self._preguntar(frase, sistema, formato)
        self.motivo = self.estado if r is None else f"{self.NOMBRE} no lo tomó como un pedido"
        return r

    def _preguntar(self, frase, sistema, formato):
        if not self.clave:
            return None
        if not self.lugar():
            self.estado = f"Llegué al tope de {self.tope} preguntas de hoy: solo entiendo los pedidos obvios."
            return None
        t0 = time.monotonic()
        try:
            texto = self.pedir(frase, sistema, formato)
            demora = time.monotonic() - t0
            if demora > TARDE:
                raise Falla(f"{self.NOMBRE} contestó tarde y no hice nada.")
            r = json.loads(texto)
        except Falla as e:
            self.estado = str(e)
        except ValueError:
            self.estado = str(self.no_sirve())
        else:
            self.estado = f"Funciona. Última respuesta: {demora:.1f} s. Preguntas de hoy: {self.usadas} de {self.tope}."
            return r
        return None

    def no_sirve(self):
        return Falla(f"{self.NOMBRE} no dio una respuesta que sirva.")

    def error(self, codigo):
        if codigo in (401, 403):
            return Falla(f"{self.NOMBRE} no aceptó la clave. Revisala en la configuración de la aplicación.")
        if codigo == 429:
            return Falla(f"{self.NOMBRE} está limitando los pedidos de esta cuenta, o se quedó sin saldo.")
        return Falla(f"{self.NOMBRE} contestó con un error ({codigo}). Si sigue, revisá el saldo de la cuenta.")

    def sin_conexion(self):
        return Falla(f"No pude hablar con {self.NOMBRE}: sin internet o tardó demasiado.")


class Claude(Interprete):
    NOMBRE, MODELOS = "Claude", ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5")

    def __init__(self, clave, modelo=None, tope=300, falta="", **cliente):
        super().__init__(clave, modelo, tope, falta)
        self.cliente = anthropic.Anthropic(api_key=clave, max_retries=1, timeout=anthropic.Timeout(4, connect=3),
                                           **cliente) if clave else None

    def pedir(self, frase, sistema, formato):
        pedido = dict(
            model=self.modelo, max_tokens=1024,
            system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": frase}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": formato}})
        try:
            if self.modelo.startswith("claude-haiku"):
                r = self.cliente.messages.create(**pedido)
            else:  # si el filtro de seguridad rechaza una frase por error, contesta otro modelo en el mismo pedido
                r = self.cliente.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **pedido)
        except anthropic.APIStatusError as e:
            raise self.error(e.status_code) from None
        except anthropic.APIConnectionError:  # incluye la espera agotada
            raise self.sin_conexion() from None
        texto = next((b.text for b in r.content if b.type == "text"), None)
        if r.stop_reason != "end_turn" or texto is None:
            raise self.no_sirve()
        return texto


class ChatGPT(Interprete):
    NOMBRE, MODELOS = "ChatGPT", ("gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna")

    def __init__(self, clave, modelo=None, tope=300, falta="", base_url="https://api.openai.com"):
        super().__init__(clave, modelo, tope, falta)
        self.url = base_url + "/v1/responses"

    def pedir(self, frase, sistema, formato):
        cuerpo = json.dumps({
            "model": self.modelo, "store": False, "max_output_tokens": 2048, "reasoning": {"effort": "low"},
            "input": [{"role": "system", "content": sistema}, {"role": "user", "content": frase}],
            "text": {"format": {"type": "json_schema", "name": "acciones", "strict": True, "schema": formato}}}).encode()
        for ultimo in (False, True):  # un solo reintento, y solo si el problema es de ellos o de la red
            req = urllib.request.Request(self.url, data=cuerpo, headers={
                "Authorization": f"Bearer {self.clave}", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=4) as r:
                    d = json.loads(r.read())
                break
            except urllib.error.HTTPError as e:
                e.close()
                if ultimo or e.code < 500:
                    raise self.error(e.code) from None
            except (OSError, http.client.HTTPException):
                if ultimo:
                    raise self.sin_conexion() from None
        try:
            partes = [p for x in d["output"] if x["type"] == "message" for p in x["content"]]
            if d["status"] != "completed" or [p["type"] for p in partes] != ["output_text"]:  # cortada o rechazada
                raise self.no_sirve()
            return partes[0]["text"]
        except (KeyError, TypeError):
            raise self.no_sirve() from None


def crear(clave_claude="", clave_chatgpt="", modelo=None, tope=300):
    """El modelo elegido decide a quién se le pregunta. Nunca se usa la otra clave sin avisar."""
    modelo = modelo or Claude.MODELOS[0]
    clases = {Claude: (clave_claude or "").strip(), ChatGPT: (clave_chatgpt or "").strip()}
    elegida, otra = (ChatGPT, Claude) if modelo in ChatGPT.MODELOS else (Claude, ChatGPT)
    falta = ""
    if clases[otra] and not clases[elegida]:
        falta = (f"Pusiste la clave de {otra.NOMBRE}, pero el modelo elegido es de {elegida.NOMBRE}. "
                 f"Elegí uno de {otra.NOMBRE} en la configuración.")
    return elegida(clases[elegida], modelo, tope, falta)
