# Práctica 18B.3 · Cambiar de rumbo mientras Serena habla

Alfred explica por qué oscila un motor con control PID. A mitad dices «Espera, ¿qué es la ganancia proporcional de ese controlador?». Serena se calla, terminas la frase y ves lo que se entendió. **No se envía nada hasta que lo confirmas con el botón.** Entonces llega la respuesta nueva, que ya sabe de qué controlador hablas, y la explicación anterior no vuelve a sonar.

Es una práctica aparte. Tiene una pregunta y una redirección por ensayo, y ahí termina. No hay escucha permanente, palabra de activación, continuación automática, herramientas ni recuerdos. La [práctica 17](PRACTICA17.md) y la [18B.2](PRACTICA18B2.md) siguen igual.

## Hacer la prueba

Con el [entorno de voz](VOZ.md), Serena, Silero y Small instalados:

```powershell
.\.venv\Scripts\python.exe src\practica18b3.py
```

Arranca en **SIMULACIÓN**, sin red, claves ni costes. Las respuestas son de prueba y no entienden lo que dices: la primera es siempre la misma y la segunda cuenta qué mensajes recibió. Sirve para comprobar la interrupción, la confirmación y el contexto. No dice nada sobre la calidad de una respuesta real.

1. Elige el micrófono USB y las bocinas, con un volumen algo mayor de lo habitual. No los cambies después.
2. Haz con F8 las dos tomas de preparación, en silencio.
3. Puedes cambiar la pregunta inicial. Pulsa F8 para empezar el ensayo. **El micrófono se abre cuando Serena empieza a leer**, no antes.
4. Con «Ya puedes interrumpir», habla de un tirón y luego calla.
5. Revisa el texto. Corrígelo si hace falta y pulsa «Confirmar» o «Descartar». Si no habías hablado, pulsa «Yo no hablé».
6. Al terminar, pulsa «Copiar resumen».

| Toma | Qué haces |
| --- | --- |
| 1 y 2 | Silencio. Ajustan la resta del eco y fijan el umbral |
| 3 | Interrumpes y confirmas |
| 4 | Interrumpes y descartas |
| 5 | No hablas. Serena debe terminar sola |

Una frase corta es mejor. Tras el corte hay seis segundos en total, y el último se va en la pausa que marca el final.

### Modo real, opcional

```powershell
.\.venv\Scripts\python.exe src\practica18b3.py --real
```

Usa el proveedor ya configurado y **puede generar costes**. Son las dos preparaciones y un solo ensayo, con **dos consultas como máximo en toda la ventana**. Cada una se confirma aparte, también la pregunta inicial. Si descartas o falla la captura, puedes repetir la lectura con la misma pregunta sin otra consulta. La clave se lee al confirmar la primera.

## Cuándo escucha

- Un ensayo abre el micrófono **una vez**, durante la primera lectura. Está cerrado al arrancar, mientras se consulta, mientras decides, mientras trabaja Small y durante la segunda respuesta.
- La captura es la de la 18B.2: bloques de 20 ms, 0.3 s de alineación, 6/8 con Silero, 0.8 s conservados de antes de decidir, final tras un segundo de pausa y seis segundos por reloj como máximo.
- La respuesta entera se prepara antes de sonar. Así se conoce el audio exacto que hay que restar y cuánto se entregó.
- Si la respuesta no se puede leer completa, o su lectura dura menos de 5 s o más de 30, queda en pantalla y el micrófono no se abre.
- Si nadie interrumpe, Serena termina y no hay transcripción ni segunda consulta.
- Si falta uno de los equipos elegidos, avisa. No usa otro.

## Qué se envía y cuándo

El texto reconocido es un borrador. Se envía **solo** lo que apruebes, tal como quede después de corregirlo, y una vez.

- Cada interrupción pide su propia confirmación. No sirve un permiso anterior, la voz, una tecla ni dejar pasar el tiempo.
- A los dos minutos sin decidir, caduca y no se envía.
- Una frase dudosa, vacía, incompleta, que llegó al límite o sin cierre confirmado no llega a poder confirmarse.
- «No», «Cancela» o «Abre la calculadora» son texto. No ejecutan ni autorizan nada.
- Una frase que pide guardar un recuerdo se rechaza en pantalla.

Con la redirección viajan tu pregunta inicial, la respuesta interrumpida, un aviso de la aplicación, la fecha y la hora, las instrucciones de Alfred y el texto aprobado. **Nunca viaja audio.** Un borrador descartado no entra en el contexto, y cada ensayo empieza sin el anterior.

El aviso dice que la lectura se interrumpió y qué parte del audio se entregó a las bocinas, de diez en diez por ciento. Añade que **no consta hasta dónde se oyó** ni si se leyó en pantalla, y que no dé por sabido el resto. No se inventa una frontera exacta.

Si te detecta cuando ya no quedaba lectura por entregar, puedes confirmar o descartar igual, pero **no fue una interrupción**. La ventana te lo dice antes de decidir y el aviso cambia: la lectura ya se había entregado entera y no consta que se acortara.

## Cómo se impide un envío de más

`Gate` está entre el núcleo y el proveedor. Una aprobación vale para un texto exacto y para una petición, y se gasta al usarla, también si después falla. Sin ella no sale nada. Además:

- quita el catálogo de herramientas y rechaza una respuesta que pida una;
- convierte un corte de red en un error definitivo, porque el núcleo reintentaría una vez;
- limita cada consulta a 60 segundos. Una respuesta que llegue después se descarta;
- cuenta las peticiones que salieron y las que recibieron respuesta.

El permiso para conversar se retira al terminar cada consulta.

## Cancelar

Esc, minimizar o cerrar detienen la captura y la lectura, anulan la confirmación y descartan lo que llegue tarde. Si el texto ya había salido, la ventana lo dice: en modo real pudo generar costes y no se puede deshacer. No se repite nada por su cuenta.

La conversación solo está en memoria. Se borra de la ventana al empezar otro ensayo, reiniciar o cerrar. El resumen no contiene frases, nombres de equipos ni rutas.

## Qué cuenta el resumen

- El modo y, de cada ensayo, primero qué pasó con la lectura y después qué pasó con el texto. Son cosas distintas: un envío correcto no convierte en corte una detección al final.
- Cuántas interrupciones cortaron la lectura y en cuántas el texto acabó como se pidió. Un ensayo de interrupción solo cumple con las dos.
- Los falsos cortes. En el ensayo sin hablar lo es cualquiera. En los demás, el que marques con «Yo no hablé». Que el texto se rechace o se descarte no lo cambia.
- Los cortes, detecciones sin corte, textos mostrados, confirmaciones, descartes y peticiones de **toda la ventana**, también de los ensayos repetidos, cancelados o fallidos.
- Los tiempos de Small, de la IA y desde que confirmas hasta la voz de Serena. **Lo que tardas en decidir va aparte: no es latencia.**
- De cada detección que marques con «Yo no hablé», cuándo ocurrió y cómo estaba el nivel del eco. Son datos para orientarse. No hace falta repetir una serie larga ni explican la causa.

## Resultados simulados

Series en tiempo real con la ventana, Serena, Silero y Small reales. El equipo, su cola, la sala, la persona y el proveedor eran simulados. La lectura inicial dura 19.2 s, casi el doble que en la 18B.2.

| Serie | Resultado |
| --- | --- |
| Nivel estable, 48 kHz | 3/3 ensayos como pedía la consigna |
| Interrupción a los 10.8 s, 44.1 kHz, relojes con −100 ppm de diferencia | 3/3 |
| Nadie habla, relojes con 100 ppm de diferencia | 0/3 cortes falsos |
| «Espera, primero explícame qué es la ganancia proporcional de ese controlador», 5 s de voz | 3/3, con la frase completa |
| Una frase de 7.35 s | Llega al límite y se rechaza en 2/2. No se envía |
| Nadie habla, ganancia −6 dB de golpe a los 8 s | **3/3 cortes falsos** |

- **En dos de esos tres cortes falsos Small escribió algo que nadie dijo**, «Anancia.» y «¡Adiós!». En el otro lo rechazó por dudoso. No se envió nada. Es el motivo de que cada texto espere una decisión.
- En esos cortes el nivel del eco no mostró el cambio, porque se mide hasta justo antes de decidir. Que el resumen dé un nivel normal no descarta un salto de ganancia.
- Se envió una petición por la pregunta y otra por cada confirmación. La segunda llevó la pregunta, el aviso, la respuesta interrumpida, la fecha y el texto aprobado, y ninguna herramienta.
- Desde confirmar hasta la voz de Serena pasaron de 2.1 a 2.8 s, con 0.8 s de espera ficticia de la IA. En modo real depende del proveedor, como se ve en el [ensayo real](#ensayo-real).

## Serie física con el proveedor simulado

Con micrófono y bocinas, **2 de 3 ensayos salieron como pedía la consigna**. La interrupción se notó natural, la frase llegó completa, confirmar resultó cómodo y la espera, moderada. El descarte no envió nada.

**En el ensayo sin hablar hubo un falso corte** a mitad de la lectura. Small rechazó lo captado por dudoso y no hubo borrador ni otra consulta. La privacidad funcionó, pero el corte sigue contando como falso. El nivel del eco era normal. Quizá sonó un chasquido de dedos, sin constancia de que coincidiera. **La causa queda abierta.**

## Ensayo real

Con micrófono, bocinas y OpenAI, **el ensayo salió como pedía la consigna, 1 de 1**. Se cuenta aparte de la serie anterior, que sigue en 2 de 3.

- La interrupción se notó natural. Alfred mantuvo el contexto, respondió a la duda nueva y no volvió a la explicación anterior.
- Salieron dos peticiones, la pregunta y la redirección, y las dos tuvieron respuesta. El servicio aceptó la lista de herramientas vacía en esta configuración. Hubo además una cancelación y ningún fallo.
- Desde confirmar hasta que empezó la salida pasaron casi seis segundos, cuatro de ellos de la consulta. El resto junta preparar la voz y abrir las bocinas, sin separarlos, y no incluye el retardo acústico. La espera se percibió moderada y aceptable.
- Gustó el tono sobrio, así que se conserva. Acortar la espera queda para después.

**Qué no demuestra.** Es un solo caso. No se registraron falsos cortes, pero eso no resuelve el de la serie anterior ni dice qué pasaría con ruido. La resta quitó unos 7 dB de eco, frente a unos 15 en esa serie, y los impulsos simulados de abajo no cubren ese nivel. Cada interrupción sigue necesitando tu confirmación.

## Impulsos breves, en simulación

Se comparó la misma lectura con y sin un ruido de pocos milisegundos: un golpe seco, un chasquido o un golpe en la mesa. El detector y sus umbrales eran los de la práctica. Serena y Silero, los reales. La sala, el fondo y los ruidos eran simulados, con el eco y la resta ajustados a los niveles de la serie física. Lo que la resta no quita se imitó de dos maneras, porque no se sabe cómo es el de verdad.

| | Sin eco residual | Residuo distorsionado | Residuo parecido a la voz |
| --- | --- | --- | --- |
| Silero activo sin ningún ruido | 0 % | del 2 al 5 % de la lectura | del 83 al 88 % |
| Lecturas cortadas sin ningún ruido | 0/2 | 0/8 | 0/8 |
| Cortes con un ruido, por toda la lectura | 2/792 | 40/1584 | 290/528 |

**Lo que se reproduce.** Un ruido breve sube el nivel, y la resonancia de la sala lo mantiene los 160 ms que pide la regla. Silero casi nunca lo toma por voz. El corte llega cuando coincide con un momento en que Silero ya reaccionaba al resto de Serena: así fue en 30 de 40 cortes con un residuo y en 272 de 290 con el otro. También se reprodujo a ritmo real con la práctica completa, con un corte falso y el texto rechazado por dudoso.

**Lo que no se sabe.** Con el residuo distorsionado hay pocos momentos sensibles, y uno cae junto al corte de la serie física en las ocho salas. Ahí un golpe seco o un chasquido fuertes cortaron en 157 de 480 intentos. Es compatible con lo ocurrido, no una prueba:

- Con el otro residuo casi toda la lectura es sensible y coincidir no significa nada.
- Al nivel le faltaban ahí de 4 a 9 dB. Podría ponerlos cualquier ruido, no solo un chasquido.
- En la serie no se registró ningún sonido ni qué hizo Silero en ese momento.

No se cambiaron umbrales ni se añadieron demoras. Un solo control no permite elegir un ajuste ni saber cuántas voces reales se perderían con él.

## Límites

- **Puede haber cortes sin que nadie hable.** Ocurrió en la primera serie física de la 18B.2 y en el control de la serie física de esta. Un ruido breve que coincida con el eco residual es una explicación posible, sin confirmar. Por eso el texto siempre espera tu decisión.
- La ventana no sabe si un corte lo provocaste tú. En los ensayos de interrupción cuenta como tuyo mientras no pulses «Yo no hablé».
- Un cambio de ganancia del micrófono puede parecer una voz, y Small puede escribir palabras que nadie dijo.
- Una frase de más de unos cinco segundos llega al límite y se pierde. Hay que repetir el ensayo.
- Small escribe a veces sin signos o con otra palabra. Corregir a mano es parte de la prueba.
- Lo que se entregó a las bocinas no demuestra qué se oyó.
- El modo real se probó en un ensayo y con una configuración. Con otro modelo habría que comprobar otra vez que acepta la petición sin herramientas.

## Estado

Probada con dobles, en simulación y con micrófono y bocinas: 2 de 3 ensayos con el proveedor simulado y, aparte, 1 de 1 con OpenAI. Queda abierto el falso corte del control. La confirmación en pantalla se mantiene. La [práctica 18B.4](PRACTICA18B4.md) la une a la llamada y al seguimiento de la 17.
