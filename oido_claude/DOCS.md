# Oído con Claude

Escucha sin palabra clave y maneja aire, luz y persiana.

## Cómo decide
1. Whisper transcribe adentro de Home Assistant.
2. Los pedidos obvios ("prendé la luz", "qué calor") se resuelven ahí mismo, sin internet.
3. Las frases dudosas se le consultan a Claude, que elige una acción de una lista cerrada o "nada". No puede tocar otra cosa.
4. Sin internet, sin clave, al llegar al tope del día o si Claude tarda, la frase dudosa no hace nada.

## Privacidad
- **El audio no sale a internet.** Desde los micrófonos hasta Home Assistant viaja sin cifrar por la red de casa.
- **El texto de las frases dudosas sí sale**, hacia Anthropic. Como escucha todo el tiempo, eso incluye pedazos de conversaciones y de la tele, no solo pedidos.
- Claude Opus 5.6 requiere que Anthropic retenga los datos 30 días.
- Oído no guarda audio ni texto: lo último que oyó está solo en memoria. "Pausar" corta la escucha.

## Qué necesita
- Internet y una clave de la API de Claude, que se paga por uso.
- Unos 4 GB de disco libres para instalarla.
- Una caja con buen procesador: Whisper corre ahí.

## Instalar
1. Ajustes → Aplicaciones → Tienda → tres puntitos → Repositorios.
2. Pegar `https://github.com/ezequielklein26/oido-claude` y agregar.
3. Buscar **Oído con Claude** e instalar.

## Configurar
En la pestaña **Configuración** de la aplicación:
- **Clave de Claude**: se crea en platform.claude.com. Se escribe solo ahí.
- **Modelo**: Opus 5.6 de entrada. Sonnet y Haiku son más baratos.
- **Preguntas por día**: tope para cuidar el gasto, 300 de entrada. La cuenta vuelve a cero al reiniciar la aplicación.

Guardar y reiniciar la aplicación. Después, en el menú lateral, **Oído con Claude**:
1. **Ambientes**: agregar uno y elegir su aire, su luz y su persiana. Cerraduras, válvulas, cámaras y portones no se pueden elegir.
2. **Micrófonos**: los de WiFi aparecen solos; se conectan al puerto **8766**. El USB se elige en la configuración de audio de la aplicación.
3. Arranca en **modo prueba**. "Accionar de verdad" se activa a mano.

No usar los mismos micrófonos y aparatos en Oído y en Oído con Claude a la vez: harían todo dos veces.
