# Práctica 17 · Conversación continua

Llamas a Alfred una vez y sigues hablando. Tras cada respuesta, el micrófono vuelve a abrirse unos segundos para que preguntes otra cosa o aclares un dato sin decir «Alfred». Todo lo demás funciona como en la [práctica 16B](PRACTICA16B.md): Small y Serena en el equipo, el núcleo de Alfred con su permiso y solo consultas de lectura.

## Primero sin coste

La simulación usa tu micrófono, Small y Serena, pero no consulta a OpenAI. Sus respuestas son fijas y dicen cuántos mensajes tuyos lleva la sesión, para comprobar que se conserva el hilo. La ventana muestra **SIMULACIÓN** en el título y en el resumen.

```powershell
.\.venv\Scripts\python.exe src\practica17.py --simulado
```

## Con OpenAI

**Cada pregunta, también cada continuación, puede generar costes.**

```powershell
.\.venv\Scripts\python.exe src\practica17.py
```

## Guion principal

Espera **Listo para empezar** y pulsa **F8**. La ventana pregunta si quieres el seguimiento. Elige **Activar el seguimiento**.

| Paso | Qué haces | Qué debe pasar |
| --- | --- | --- |
| 1 | «Alfred» y espera el saludo | Serena dice «¿Sí, señor?» una sola vez. |
| 2 | «El motor de mi proyecto oscila al cambiar la referencia del PID. ¿Qué revisarías primero?» | Aparece tu pregunta y el permiso. Pulsa **Permitir en esta ventana**. Serena responde. |
| 3 | Espera **Puedes seguir hablando** y di «¿Y si reduzco esa ganancia a la mitad?» | Responde sin otro saludo ni otro permiso, sobre la misma ganancia. |
| 4 | Otra vez tras la señal: «¿Cómo comprobaría si mejoró?» | Responde y vuelve a **Di «Alfred»**. |

En tandas separadas, empezando cada una con «Alfred» y una pregunta:

- **Silencio.** Tras la respuesta no digas nada. A los 6 s vuelve a **Di «Alfred»** sin hablar ni enviar nada.
- **«Eso es todo».** Dilo tras una respuesta. La sesión termina y el micrófono se cierra.
- **Sin seguimiento.** Al pulsar F8 elige **Solo con el nombre**. Tras cada respuesta hay que volver a decir «Alfred».
- Si no reconoce tu «Alfred», **F9** sigue preguntando sin el nombre.

Al terminar pulsa **Copiar resumen**. No incluye lo que se dijo. Anota también si 6 s te dieron tiempo para pensar, si siempre supiste cuándo escuchaba, si cada respuesta siguió el tema y si se envió algo que no querías.

## Cuándo escucha

- Nunca antes de F8 ni mientras eliges el modo. El seguimiento se elige en cada sesión y termina con ella.
- **Di «Alfred»**: el micrófono está abierto, esperando la llamada. **Puedes seguir hablando**: está abierto para una continuación y muestra los segundos que quedan. **Micrófono cerrado**: no escucha.
- Tras una respuesta, el micrófono no se abre hasta que la salida de audio terminó y pasó un cuarto de segundo, para no oír la cola de Serena. Nunca escucha mientras habla.
- Los 6 s limitan cuándo empiezas a hablar, no cuánto dura la frase. Una frase que empieza a tiempo sigue con los límites de la 16B: hasta 12 s y cierre tras un segundo de silencio. Si al vencer acaba de sonar algo, espera como mucho 0.8 s a que se confirme la voz.
- Cada llamada admite la pregunta y **dos continuaciones**. Después vuelve a **Di «Alfred»**. El contexto se conserva hasta cerrar la ventana.
- No hay seguimiento tras una respuesta que quedó en pantalla, una pregunta que no entendió o un fallo. Vuelve a esperar el nombre sin pedir que repitas.
- La sesión dura como máximo cinco minutos y termina tras un minuto sin un intercambio. El silencio, el ruido o una voz rechazada no la prolongan.
- Esc, minimizar o cerrar terminan la sesión en cualquier momento. Lo que llegue después se descarta. Cancelar no recupera lo ya enviado.

## Qué se envía

- El permiso de la 16B, con tu primera pregunta visible. **Vale para esa pregunta y las siguientes de esta ventana, también las continuaciones sin nombre.** Si dices que no, la sesión termina sin enviar.
- Con el seguimiento, **cualquier voz cercana que empiece en esos 6 s puede transcribirse y enviarse**, también la de otra persona. Silero distingue la voz del ruido, pero no a quién pertenece.
- No se envían el audio, las tomas sin voz, las que Small no entiende ni las que duran demasiado. «Alfred» solo vuelve a saludar sin enviarse. «Alfredo» no activa nada.
- «Eso es todo», «Gracias, eso es todo» y «Termina la conversación», como frase completa, terminan la sesión sin consultar. «No termines la conversación» o «Gracias, pero ¿y si bajo la ganancia?» van a la IA como cualquier pregunta. «Cancela» y «Nada» siguen volviendo a esperar el nombre.

## Cómo leer el resumen

Se mantienen los tiempos de la 16B. Además:

| Dato | Significa |
| --- | --- |
| tras «Alfred», tras el botón, en continuación | Cómo empezó cada respuesta de la IA |
| empezó a hablar | Segundos desde la invitación hasta tu voz en una continuación. Sirve para ajustar los 6 s |
| Llamada | Qué siguió a cada llamada: respuestas y por qué volvió a esperar el nombre o terminó |
| Consultas a la IA | Peticiones al proveedor. Una respuesta puede necesitar más de una si consulta el equipo |

## Ajustes

Los 6 s y las dos continuaciones son valores de prueba. Están juntos al principio de `src/alfred/voice/continua.py`, en `FOLLOW` y `FOLLOWUPS`.

## Verificación

Las pruebas automáticas usan el núcleo real con proveedor, voz, reloj y dispositivos simulados. Cubren el hilo en tres respuestas, la aclaración breve, el silencio, la voz que empieza a 5.8 s, la voz tras los 6 s, el teclado, el retardo del detector, despedidas y negaciones, «Alfred» y «Alfredo» en el seguimiento, el permiso rechazado, los límites de tiempo y Esc en cada etapa.

En un ensayo con Small, Silero y Serena reales, voz sintética a velocidad real y el proveedor simulado, una llamada dio tres respuestas con un saludo. La tercera pregunta empezó a los 5.84 s y se transcribió entera. El proveedor simulado recibió uno, dos y tres mensajes, y la sesión volvió a esperar el nombre.

Validación física: en modo real, con micrófono USB y OpenAI, dos llamadas dieron cuatro respuestas leídas, dos de ellas en continuación, y ambos retornos a la espera del nombre. Se valoraron bien la naturalidad, el hilo de la conversación, la interfaz y los seis segundos. El modo simulado, todas las cancelaciones y las voces ajenas no se probaron por separado. El único problema fue que los modelos alfanuméricos eran difíciles de entender de oído.

## Modelos de componentes

La 17 deletrea en la voz las referencias técnicas, como AS5600, KY-040 o 2N2222. La pantalla y lo que recibe la IA conservan el texto original.

- Se reconoce como referencia una palabra con letras mayúsculas y cifras, con guiones opcionales. Empieza por letra, o por cifra si después una letra va seguida de otra cifra. 5V, 3.3V o 5-10V siguen siendo cantidades. Tras «modelo:» o «sensor,» también se reconoce. Dentro de una dirección, una versión o un decimal, como A1:B2 o LM2596-3.3, no.
- Se deletrea antes de leer unidades, signos o ganancias. Así «AB-05V» acaba en «uve» y no en «voltios».
- Cada letra lleva su nombre («uve», «uve doble», «i griega») y cada cifra se dice por separado. La voz monta la referencia nombre a nombre, con silencios fijos: unos 100 a 160 ms entre letras o cifras, algo más entre grupos y en torno a «guion», y unos 300 a 400 ms antes de seguir la oración. Al final de la respuesta no añade espera. La prosa conserva su ritmo.
- Cada nombre se sintetiza una vez por ventana y se reutiliza. Mientras la IA piensa se preparan las cifras y «guion». Al responder se sintetizan a la vez, de tres en tres, la prosa y los nombres que falten. En una ventana nueva, el primer tramo con un modelo tarda unos 0.2 a 0.5 s más que en la ronda anterior.
- Cada aparición se sigue por su posición de principio a fin. Un modelo que empieza como otro, como ESP32 y ESP32-S3 o EC1 y EC11, llega entero, una vez por aparición y en orden. La prosa que coincide con un deletreo sigue siendo prosa.
- Una referencia nunca se reparte entre dos audios. Si la respuesta deletreada no cabe en los límites de lectura, queda en pantalla entera.
- Una respuesta que menciona un código de autenticación queda en pantalla, aunque solo lo explique: de verificación, autenticación, acceso, seguridad, activación, confirmación, desbloqueo o recuperación. No depende del valor, del verbo ni del orden, así que «1234 es tu código de verificación» también queda. «Código» a secas, «código de colores» y «código del programa» se siguen leyendo.
- Una respuesta que declara otro dato privado con su valor queda en pantalla, aunque no haya ningún modelo: «El número de serie es …», «La licencia es …» o «Serie: …», también en minúsculas, con espacios, tras quitar negritas o con palabras en medio, como «El número de serie de tu placa es …». El valor debe tener alguna cifra o ir en mayúsculas. Tras una etiqueta que solo nombra un identificador, como «número de serie», «número de cuenta», IMEI, IBAN, CLABE o CURP, basta con declararla con «es», «son» o «:», sin mirar el valor ni lo que siga: «El número de serie es abcdefgh y está en la caja.». Una palabra corriente no se distingue de un código de letras, así que ante la duda queda en pantalla. «Licencia» y «usuario» siguen necesitando un valor con cifras o en mayúsculas. Mencionar sin valor «en serie», «esta serie», «el usuario» o «el número de resistencias» no la bloquea.
- También queda en pantalla una referencia de más de 14 caracteres o cuatro guiones, una que une cifras con un guion, como 12-34, y una letra pegada a una cantidad, como «ab-05V», para no leerla como voltios.
- La indicación al modelo le pide escribir los modelos con su grafía exacta y solo si los conoce con certeza.
- La 16B no cambia.

En una comparación a ciegas de 55 s entre la ronda 2 y la 3, con tres frases, se eligió la ronda 3 en los tres casos. Se conservan sus pausas y el ritmo 1.10. Se percibe algo lenta y robótica: queda para una futura revisión de naturalidad. No se midieron aciertos por carácter.

## Límites conocidos

- Los de la 16B, incluidos el ritmo de 1.10 y el espaciado de las enumeraciones técnicas.
- Una persona cercana puede iniciar una continuación. No hay identificación del hablante.
- Si Small inventa texto con un ruido que Silero tomó por voz, esa continuación se enviaría. Los filtros de confianza de Small reducen el riesgo, pero no lo eliminan.
- Tras una despedida Serena no dice nada. La ventana muestra que la sesión terminó.
- No se puede interrumpir a Serena con la voz.
- La lista de etiquetas privadas es heurística. Una respuesta inocente como «El código de error es 3», «Un código de acceso sirve para entrar en una cuenta» o «El IMEI es un identificador del teléfono» queda en pantalla por precaución. En los identificadores que no son códigos de autenticación, no detecta un valor de solo letras sin verbo, como «el número de serie abcdefgh está en la caja», ni un valor tras un inciso entre comas o antes de la etiqueta, como «AB12 es tu número de serie». La 16B no tiene este filtro; extenderlo queda aplazado. Las referencias en minúsculas o con mayúsculas y minúsculas mezcladas, como «esp32», se leen como antes.
