# Oído con Claude

Escucha sin palabra clave y maneja aire, luz y persiana.

## Cómo decide
1. Whisper transcribe adentro de Home Assistant.
2. Los pedidos obvios ("prendé la luz", "qué calor") se resuelven ahí mismo, sin internet.
3. **Todo lo demás lo interpreta Claude o ChatGPT**, el que elijas, dicho como salga: "vamos a ver una peli, bajá todo y dejame una lucecita", "poné el aire en 22", "un poco menos", "apagá la luz del living".
4. Solo puede manejar el aire, la luz y la persiana de los ambientes configurados, con valores dentro de límites fijos. Ante una charla que no pide nada, no debería hacer nada; puede equivocarse.
5. Sin internet, sin clave, al llegar al tope del día o si la respuesta tarda, solo andan los pedidos obvios.

Cada frase dura hasta 12 segundos y se corta con 0,6 segundos de silencio: conviene decir el pedido de corrido.

## Privacidad
- **El audio no sale a internet.** Desde los micrófonos hasta Home Assistant viaja sin cifrar por la red de casa.
- **El texto de casi todo lo que se oye sí sale**, hacia Anthropic u OpenAI, según el modelo elegido: charlas y tele incluidas. Va junto con los nombres de los ambientes, cómo están sus aparatos y lo último que hizo Oído.
- Claude Opus 5.6 requiere que Anthropic retenga los datos 30 días. OpenAI guarda registros hasta 30 días para controlar abusos.
- Oído no guarda audio ni texto: lo último que oyó está solo en memoria. "Pausar" corta la escucha.

## Qué necesita
- Internet y una clave de la API de Claude o de OpenAI, que se paga por uso. La suscripción de ChatGPT no incluye la API.
- Unos 4 GB de disco libres para instalarla.
- Una caja con buen procesador: Whisper corre ahí.

## Instalar
1. Ajustes → Aplicaciones → Tienda → tres puntitos → Repositorios.
2. Pegar `https://github.com/ezequielklein26/oido-claude` y agregar.
3. Buscar **Oído con Claude** e instalar.

## Configurar
En la pestaña **Configuración** de la aplicación:
- **Clave de Claude**: se crea en platform.claude.com. Se escribe solo ahí.
- **Clave de ChatGPT**: la de la API, de platform.openai.com. Alcanza con una de las dos claves.
- **Modelo**: decide a quién se le pregunta. Los `claude-` usan la clave de Claude y los `gpt-`, la de ChatGPT. Opus 5.6 de entrada.
- **Preguntas por día**: tope para cuidar el gasto, 300 de entrada. La cuenta vuelve a cero al reiniciar la aplicación.

- **Transcriptor** (opcional): dirección de una Mac que transcribe con un Whisper más grande y su placa gráfica. Ver abajo. Si no contesta, se transcribe adentro.

Guardar y reiniciar la aplicación. Después, en el menú lateral, **Oído con Claude**:
1. **Ambientes**: agregar uno y elegir su aire, su luz y su persiana. Cerraduras, válvulas, cámaras y portones no se pueden elegir.
2. **Micrófonos**: los de WiFi aparecen solos; se conectan al puerto **8766**. El USB se elige en la configuración de audio de la aplicación.
3. Arranca en **modo prueba**. "Accionar de verdad" se activa a mano.

## Transcribir con la Mac
Para Home Assistant dentro de UTM en una Mac con chip Apple. El audio no sale de la Mac. En una carpeta con `mac/oido_mac.py`:
1. `python3 -m venv venv && venv/bin/pip install pywhispercpp==1.5.3 numpy`
2. Bajar [ggml-large-v3-turbo-q5_0.bin](https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin) (574 MB) a esa carpeta con el nombre `turbo.bin`.
3. `venv/bin/python oido_mac.py`
4. En la configuración de la aplicación, **Transcriptor**: `http://192.168.64.1:8770`.

No usar los mismos micrófonos y aparatos en Oído y en Oído con Claude a la vez: harían todo dos veces.
