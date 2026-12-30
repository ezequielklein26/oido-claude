"""Le pregunta a Claude qué quiso decir una frase. Salen el texto y cómo están los aparatos elegidos: nunca audio.
Cualquier problema (sin clave, sin internet, tarde, respuesta rara) devuelve None, y Oído no toca nada."""
import json, logging, threading, time
import anthropic

MODELOS = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5")
TARDE = 8  # segundos: una respuesta más vieja que esto ya no sirve
# La librería puede registrar los pedidos, con la frase adentro. Acá no se registra nada.
for _n in ("anthropic", "httpx2", "httpcore2"):
    logging.getLogger(_n).setLevel(logging.CRITICAL)


class Claude:
    def __init__(self, clave, modelo=MODELOS[0], tope=300, **cliente):
        if modelo not in MODELOS:
            raise ValueError("modelo inválido")
        self.modelo, self.tope = modelo, tope
        self.dia, self.usadas, self.candado = None, 0, threading.Lock()
        self.estado = "Todavía no le pregunté nada." if clave else "Falta la clave de Claude: solo entiendo los pedidos obvios."
        self.motivo = ""  # por qué la última pregunta terminó en nada
        self.cliente = anthropic.Anthropic(api_key=clave, max_retries=1, timeout=anthropic.Timeout(4, connect=3),
                                           **cliente) if clave else None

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
        self.motivo = self.estado if r is None else "Claude no lo tomó como un pedido"
        return r

    def _preguntar(self, frase, sistema, formato):
        if not self.cliente:
            return None
        if not self.lugar():
            self.estado = f"Llegué al tope de {self.tope} preguntas de hoy: solo entiendo los pedidos obvios."
            return None
        t0 = time.monotonic()
        try:
            r = self.pedir(frase, sistema, formato)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            self.estado = "Claude no aceptó la clave. Revisala en la configuración de la aplicación."
        except anthropic.RateLimitError:
            self.estado = "Claude está limitando los pedidos de esta cuenta."
        except anthropic.APIStatusError as e:  # sin el texto del error: podría repetir la frase
            self.estado = f"Claude contestó con un error ({e.status_code}). Si sigue, revisá el saldo de la cuenta."
        except anthropic.APIConnectionError:  # incluye la espera agotada
            self.estado = "No pude hablar con Claude: sin internet o tardó demasiado."
        else:
            demora = time.monotonic() - t0
            if r.stop_reason != "end_turn":
                self.estado = "Claude no dio una respuesta que sirva."
            elif demora > TARDE:
                self.estado = "Claude contestó tarde y no hice nada."
            else:
                self.estado = f"Funciona. Última respuesta: {demora:.1f} s. Preguntas de hoy: {self.usadas} de {self.tope}."
                try:
                    return json.loads(next(b.text for b in r.content if b.type == "text"))
                except (StopIteration, ValueError):
                    self.estado = "Claude no dio una respuesta que sirva."
        return None

    def pedir(self, frase, sistema, formato):
        pedido = dict(
            model=self.modelo, max_tokens=1024,
            system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": frase}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": formato}})
        if self.modelo.startswith("claude-haiku"):
            return self.cliente.messages.create(**pedido)
        # Si el filtro de seguridad rechaza una frase por error, contesta otro modelo en el mismo pedido.
        return self.cliente.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **pedido)
