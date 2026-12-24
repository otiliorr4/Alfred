# Práctica 18B.2 · Escuchar la interrupción completa

Dices «No abras el programa todavía» mientras habla Serena. Ella se calla y Alfred muestra la frase desde «No» hasta «todavía». Perder la negación invertiría la intención, así que lo que se mide es si la frase llega **entera**.

Es una práctica aislada. La transcripción solo se ve en la ventana y se borra. No se ejecuta nada, no hay respuesta hablada, no usa la red y no está conectada al chat ni a la [práctica 17](PRACTICA17.md). La [18B.1](PRACTICA18B1.md) sigue igual.

## Hacer la prueba

Con el [entorno de voz](VOZ.md), Serena, Silero y Small instalados:

```powershell
.\.venv\Scripts\python.exe src\practica18b2.py
```

1. Espera a que carguen Small y Serena. Si falta uno, avisa y no abre el micrófono.
2. Elige el micrófono USB y las bocinas, con un volumen algo mayor de lo habitual. No lo cambies después.
3. Lee la consigna y pulsa F8. Sigue la señal grande: **TECLEA** o **HABLA**. No digas «Alfred» antes.
4. Cuando Serena se calla, **el micrófono sigue abierto**. Termina la frase y guarda silencio.
5. Con el micrófono ya cerrado, compara el texto con lo que dijiste y responde. «Todo bien» rellena las cinco filas.
6. Con la última respuesta aparece el balance. Pulsa «Copiar resumen».

Esc, minimizar o cerrar cancelan en cualquier momento. Repite una toma solo si te distrajiste o falló el audio.

| Tomas | Qué haces |
| --- | --- |
| 1 y 2 | Silencio. Ajustan la resta del eco y fijan el umbral |
| 3 y 5 | Controles: Serena sola y teclado. Debe terminar sin corte ni texto |
| 4 | Voz normal: «Espera, explícame el sensor» |
| 6 | Voz suave: «Mejor cambia el ejemplo» |
| 7 | Negación: «No abras el programa todavía» |
| 8 | Tecleo previo y «Cambia de tema, por favor», sin dejar de teclear |
| 9 | Exploratoria: una frase completa nada más empezar Serena |
| 10 | Exploratoria: solo «No», a mitad de la lectura |

## Cuándo escucha

- Cada F8 abre el micrófono para **una toma**. Si nadie habla, se cierra al terminar Serena y no se transcribe nada.
- Tras el corte sigue abierto hasta una **pausa de un segundo**, con un **máximo de seis segundos** desde que se pide silencio. La toma tiene además un plazo absoluto por si el equipo deja de responder.
- Ese máximo corre **por reloj** y lo vigilan el hilo que abrió el audio y la función que recibe los bloques. No depende del detector, de la ventana ni de que siga llegando audio. Pasado el límite no se acepta ningún bloque más. El detector lleva además su propia cuenta por muestras.
- La pausa la marca Silero, no el volumen. Un teclado que sigue sonando no alarga la frase.
- La pantalla distingue **«Cerrando el micrófono»** de **«Micrófono cerrado»**, que solo aparece cuando el sistema lo confirma. Si tarda más de dos segundos, avisa.
- Solo con el cierre confirmado trabaja Small.

Una captura vencida no vale, aunque el detector encuentre después la pausa en lo que tenía pendiente: ni se transcribe ni cuenta como frase completa. Tras el cierre se espera al detector tres segundos como mucho. Si no termina, la práctica lo dice y no abre otra toma, porque aún podría estar usando el modelo y su memoria. Su audio se borra en cuanto acabe, o al cerrar la práctica.

## Cómo se conserva la frase

1. **Un solo flujo.** Al detectar una voz, la función de audio entrega silencio en lugar de a Serena, pero el flujo no se cierra. Cerrarlo, como hace la 18B.1, cortaría también el micrófono.
2. **Lo anterior a la decisión.** Se guardan siempre los últimos 0.8 s, ya sin eco. Al decidir, la misma memoria deja de descartar y sigue creciendo. No hay empalme, así que no puede haber huecos ni repeticiones.
3. **Lo captado mientras se alineaba** se recupera después, ya restado. Una voz temprana pudo empezar ahí.
4. **La resta usa lo que de verdad se entregó.** Tras el corte la referencia es silencio. Seguir restando la frase completa metería a Serena en negativo.
5. Small recibe desde el principio de esos 0.8 s hasta 0.3 s después de la última voz.

**El precio es la cola del equipo.** Entregar silencio no calla las bocinas al instante: lo que ya estaba en cola termina de sonar. La 18B.1 la descarta al cerrar. Aquí son unos 80 a 100 ms más de Serena, según la cola que anuncie el equipo, a cambio de no perder ninguna muestra de la voz. El corte cae entre dos bloques y no lleva fundido.

## Transcripción

- Small local en español, CPU int8 con cuatro hilos. No recibe pistas, ni el glosario, ni la consigna.
- Un tramo dudoso rechaza la frase entera. Omitirlo podría quitar un «no».
- También se rechaza una captura con audio perdido, sin cierre confirmado o que llegó a los seis segundos.
- El texto se muestra tal cual, sin corregir. Las faltas no cuentan: «No habrás» suena igual que «No abras».

## Qué cuenta

El resumen separa cuatro pasos, y cada frase dice hasta cuál llegó:

| Paso | Significado |
| --- | --- |
| Corte | Detección tras HABLA, con voz de Serena pendiente. Mismos criterios que la 18B.1 |
| Captura | La frase acabó por una pausa y el micrófono confirmó el cierre |
| Transcripción | Small dio un texto sin tramos dudosos |
| Valoración | Dijiste que están la primera palabra, el sentido y el final, y que no se coló Serena |

- Objetivo exploratorio: **4/4 frases completas y 0/2 falsos cortes**, sin fallos. Una duda no cuenta como completa.
- Las dos exploratorias van aparte.
- Un corte tardío o con ruido se anota en su propia línea y no quita la frase.
- El balance no se ve ni se copia hasta la última respuesta, salvo con un cierre sin confirmar.
- El resumen dice a los cuántos segundos empezó a cerrarse el micrófono y cuánto tardó el sistema en confirmarlo.

El resumen dice además dónde empezó el **último tramo que Silero marcó como voz** respecto al audio conservado. Silero nota actividad, pero no sabe de quién es. Un silencio de más de 0.3 s abre otro tramo, así que no siempre es tu primera palabra.

- **Empezó dentro de lo conservado:** cuánto audio había antes. Si falta la primera palabra y sobraba medio segundo, es más probable que sea cosa de Small.
- **Venía de antes:** cuánto antes. Se desconoce su origen: pudo ser Serena, un ruido u otra voz. No es tiempo de tu voz perdido.
- **Ya sonaba al empezar a escuchar:** no se sabe desde cuándo.

Es un dato para orientarse. No cambia la puntuación. Si falta algo o no, lo dice tu valoración.

## Audio y privacidad

- El audio y el texto están solo en memoria. El audio se borra al terminar, cancelar o fallar. El texto, al acabar de valorar, repetir, reiniciar o cerrar.
- El resumen no contiene frases, audio, nombres de equipos ni rutas.
- Si cancelas mientras Small trabaja, el micrófono ya está cerrado. El cálculo termina y su resultado se descarta.
- Si falta el USB, avisa y no abre otro. Si el sistema no confirma el cierre, no abre otra toma y no transcribe.

## Resultados simulados

Series en tiempo real con la ventana, Serena, Silero y Small reales. El equipo, su cola de 90 a 100 ms, la sala y la persona eran simulados.

| Serie | Frases completas | Falsos cortes |
| --- | --- | --- |
| Nivel estable, 48 y 44.1 kHz, dos tonos de voz | 8/8 | 0/4 |
| Exploratorias de esas series | 4/4 | |
| Ventana atascada 150 ms en cada vuelta | 4/4 | 0/2 |
| Ganancia −6 dB a mitad de la frase | 4/4 | **1/2**, Serena sola |

- La negación llegó siempre entera. Small escribió «No habrás» en todas, también con la voz limpia y sin Serena.
- En doce tomas fabricadas, los 0.8 s previos dieron las mismas palabras que la voz limpia. **Quitar solo 0.1 s al inicio cambió o perdió palabras en cinco**, entre ellas las dos de «No», que se quedaron sin texto.
- Con una referencia que no se había entregado, la escucha se alargó en once de doce y en dos aparecieron palabras de Serena.
- El silencio se pidió entre 34 y 42 ms de mediana después del sonido que decide, y se entregó entre 16 y 17 ms más tarde. Después aún sonaba la cola.
- Small tardó unos 2 s por frase, con el micrófono cerrado.
- **En el falso corte por ganancia Small escribió una palabra que nadie dijo**, un resto de Serena. Antes de usar el texto para algo hay que resolver ese riesgo.
- **Hablar al principio.** Con una voz normal que empezaba entre 0 y 0.3 s después que Serena, no hubo alineación y ella terminó la frase. Desde 0.4 s hubo corte y se conservó el inicio. Son doce casos con dos tonos.

## Resultado físico

Dos series con micrófono USB y bocinas, y el mismo programa.

**La primera no sirvió para valorar el objetivo.** La persona notó cortes sin haber hablado y señales que no aparecieron. Pudieron influir el ruido o la calibración, pero no se aisló la causa.

**La segunda, en un ambiente más controlado, cumple el objetivo exploratorio.** Completó las diez tomas sin descartar ninguna.

| Tomas | Resultado |
| --- | --- |
| Cuatro frases principales, incluida la negación | 4/4 completas |
| Serena sola y teclado | 0/2 falsos cortes |
| Exploratorias: voz al comienzo y «No» aislado | 2/2 completas, aparte del objetivo |

- Los seis cortes se oyeron limpios, aunque aquí la cola del equipo termina de sonar. No se percibió texto de Serena en ninguna frase.
- Small tardó menos de dos segundos por frase. El micrófono empezó a cerrarse a los 2.5 s como máximo desde que se pidió silencio, y el sistema lo confirmó en 35 ms o menos.
- En la toma temprana la detección llegó a los 1.5 s de Serena. No prueba qué ocurre al hablar en los primeros 0.3 s.
- Serena sonó unos 9 dB por encima del fondo y la resta quitó unos 4. La serie no pone a prueba un eco más fuerte.
- En al menos una toma Silero marcó actividad desde antes del audio conservado. Se desconoce su origen, y la persona valoró completas todas las frases.
- Una serie buena después de otra con cortes sin explicar no garantiza que no vuelvan en otro ambiente.

## Límites

- Puede haber cortes sin que nadie hable. Ocurrió en la primera serie física y no se conoce la causa.
- Nada de esto mide cuándo se callan las bocinas. Para eso está tu respuesta sobre el corte.
- Una voz durante los primeros 0.3 s de Serena impide la alineación. Entonces ella termina la frase y no hay texto.
- Un cambio de ganancia del micrófono puede parecer una voz. Se calla a Serena sin que nadie hable, y Small puede escribir palabras de ella.
- Otra voz o una televisión cerca también cuentan como voz y pueden alargar la frase.
- Una pausa de más de un segundo da la frase por terminada.
- El plazo por reloj necesita que el programa siga funcionando. Si se congela entero, no guarda bloques nuevos, pero Windows mantiene el micrófono abierto hasta que cierres la práctica.
- La persona simulada usa la misma voz sintética que Serena, a otro tono. No sustituye a una voz real.

## Estado

Probada con dobles, en simulación y con micrófono y bocinas. La segunda serie física cumplió el objetivo exploratorio. El diagnóstico de los cortes de la primera queda en pausa. Sigue aislada de la conversación: qué hacer con lo entendido requiere otra decisión.
