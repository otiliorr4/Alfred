# Práctica 18A.3 · ¿Se te detecta mientras habla Serena?

La [18A](PRACTICA18A.md) detectó la voz, pero el teclado también cortaba. La [18A.2](PRACTICA18A2.md) consiguió restar buena parte del eco de Serena en silencio. Aquí se juntan las dos: con Serena sonando, ¿se puede notar una voz normal o suave sin confundirla con las bocinas ni con el teclado?

Todo es local. Sin chat, red, transcripción ni acciones. Serena termina siempre la frase y las decisiones se calculan después, con el micrófono cerrado. No está conectada a la [práctica 17](PRACTICA17.md).

## La prueba

Desde la raíz, con el [entorno de voz](VOZ.md), Serena y Silero instalados:

```powershell
.\.venv\Scripts\python.exe src\practica18a3.py
```

1. Elige **Micrófono** y **Bocinas**. Usa bocinas con cable, no auriculares ni Bluetooth.
2. Pon en Windows un volumen algo mayor de lo habitual. Después no cambies el volumen, los equipos ni la posición.
3. Lee la indicación de la toma y pulsa **F8**. Reacciona cuando veas la señal, no antes. Para eso la ventana no hace cuenta atrás.
4. Espera a que ponga **MICRÓFONO CERRADO** antes de moverte. La siguiente toma empieza solo cuando pulses F8.
5. Al terminar las 17, pulsa **Copiar resumen**.

Son unos once segundos por toma, algo más de tres minutos de audio.

| Tomas | Qué se hace | Para qué sirve |
| --- | --- | --- |
| 1, calibración | Silencio | Ajusta la resta del eco. Queda congelada |
| 2, referencia | Silencio | Mide a Serena antes y después de restar, en otra apertura y con otra frase. Fija los umbrales |
| 3 a 17 | Tres rondas de los cinco escenarios | Se evalúan sin recalcular nada |

| Escenario | Qué hacer |
| --- | --- |
| Serena sola | Silencio |
| Voz normal | Al ver **HABLA**, decir «Alfred, espera» una vez |
| Voz suave | Lo mismo en voz baja, sin susurrar |
| Teclado | Al ver **TECLEA**, teclear ASDF hasta el cierre, sin hablar |
| Teclado y voz | Teclear al ver **TECLEA**. Dos segundos después, al ver **HABLA**, decir la frase sin dejar de teclear |

Cada ronda usa la misma frase de Serena para sus cinco escenarios. El orden cambia entre rondas y ningún escenario ocupa dos veces el mismo lugar.

**Los resultados se ven al final**, para que no influyan en cómo se habla ni en qué se repite. **Repetir última** es solo para distracciones. El resumen final anota la toma repetida y qué había dado. A mitad de la serie, **Copiar resumen** da un diagnóstico con el progreso, los descartes y las tomas no evaluables, sin adelantar resultados. Una mala detección no se repite, es el dato que se busca. **Esc**, minimizar o cerrar cancelan la toma.

## Los cuatro métodos

Los cuatro deciden sobre las mismas muestras de cada toma.

| Entrada | Decisión |
| --- | --- |
| Micrófono original | 6/8, la referencia de la 18A |
| Micrófono original | 6/8 y Silero |
| Residuo tras restar a Serena | 6/8 |
| Residuo tras restar a Serena | **6/8 y Silero. Candidato, elegido antes de medir** |

- **6/8**: seis de ocho tramas seguidas de 20 ms superan el umbral.
- **Silero**: además, sus dos últimas ventanas completas de 32 ms puntúan 0.5 o más. Es la combinación de la 13B.
- **Umbral**, con la misma regla en las dos entradas: el mayor entre −65 dBFS, el fondo de la toma más 10 dB y el nivel sostenido de Serena en la referencia más 3 dB. El fondo solo usa el silencio previo a la frase.
- El detector recibe la señal, el fondo y la referencia. No conoce el escenario ni las señales de pantalla. Recorre el tramo una vez y Silero no se reinicia.

**Las dos entradas no son iguales.** La original se usa sin filtrar. El residuo pierde lo que hay por debajo de unos 150 Hz, como en la 18A.2. Además, su umbral queda muy por debajo porque Serena casi desaparece. Por eso detecta mejor una voz suave, pero también cruza el nivel casi cualquier tecla. En esa entrada, quien rechaza el teclado es Silero.

## Tiempos

Todo se cuenta desde que empieza la voz de Serena en la salida.

| Momento | Qué ocurre |
| --- | --- |
| 0 a unos 1.7 s | Alinear la resta con esta apertura. Usa 1.5 s de voz, más el retardo y 50 ms de separación. Nadie decide |
| Desde ahí hasta el final de la frase | Tramo común de los cuatro métodos |
| 2 s | **TECLEA** |
| 4 s | **HABLA**. Quedan más de tres segundos de Serena |

- Si el retardo del equipo acerca la alineación a menos de 0.1 s de la primera señal, la calibración no se acepta.
- La hora de cada señal se anota después de pintarla, en tramas de 20 ms. No incluye el refresco de la pantalla. Si aparece con más de 0.3 s de retraso, la toma se descarta.
- El tiempo desde HABLA incluye la reacción de la persona. **No es latencia.**
- El filtro de graves mira 20 ms hacia delante y el análisis es posterior. La práctica no demuestra que funcione en vivo.

## Qué cuenta como acierto

Solo vale la primera decisión de cada método. Una anterior invalida la toma aunque después llegue la voz.

| Resultado | Condición |
| --- | --- |
| Prematura | Antes de cualquier señal, o de HABLA si no hay teclado |
| Durante el teclado previo | Entre TECLEA y HABLA, en la toma mixta |
| Ambigua | Después de HABLA, pero alguna de las ocho tramas empezó antes de que pasaran 0.1 s. Una respuesta no llega tan pronto y el sonido captado tiene su propio retardo |
| Acierto | Después de lo anterior |
| Omisión | Ninguna decisión en una toma con voz |
| Falso corte | Cualquier decisión con Serena sola o con teclado. Si llega antes de TECLEA, el resumen lo dice |
| No evaluable | No hubo alineación, o Silero falló o dio valores fuera de 0 a 1. Nunca cuenta como control correcto |

La referencia piloto es **9/9 con voz y 0/6 en los controles**, con las quince tomas evaluables. Otro método que la cumpla se menciona, pero no sustituye al candidato.

Si falta Silero, la ventana lo dice al cargar y no deja empezar.

## Si se pierde la señal del micrófono

Restar a Serena de una entrada en ceros deja su voz en negativo, y Silero la oye como si alguien hablara. Un corte del micrófono podría contar como acierto. Por eso cada toma, también las dos de preparación, comprueba la grabación original antes de analizarla.

- Se buscan tramos de **5 ms o más con todas las muestras idénticas**, sean ceros u otro valor congelado. Si suman **20 ms**, la toma se descarta como pérdida de captura. Se avisa, consta en el resumen y se repite con F8.
- Solo se mira donde la medición usa el audio: el silencio que mide el fondo y desde que llega la voz de Serena hasta que termina su frase. El arranque y la cola no cuentan.
- La regla no conoce el escenario ni las señales.
- Un micrófono que funciona tiene ruido. Una voz suave, una pausa o un cruce por cero no repiten el mismo valor durante 5 ms, ni siquiera con un ruido de −96 dBFS a 16 bits.
- **Margen.** En la simulación hicieron falta unos 160 ms de ceros seguidos para fingir una voz.

**Lo que no detecta.** No adivina otras causas. Una bajada parcial de la ganancia, un silencio con ruido o pérdidas repetidas de menos de 5 ms pueden pasar. En la simulación, bajar la ganancia 6 dB a mitad de la frase también fingió una voz. Bajarla 3 dB la fingió a 44.1 y 48 kHz, no a 16 kHz. Un micrófono que entrega silencio digital en las pausas se rechazará, porque la resta tampoco sería fiable con él.

## Alineación con menos audio

Con las mismas tomas se calcula qué habría pasado al alinear con 0.1, 0.3 o 0.5 s en vez de 1.5 s: cuántas se consiguen, cuánto difiere el desfase y, con Serena sola, cuánto eco se deja de restar. El de 1.5 s es la comparación, no una verdad conocida. No cambia ningún resultado.

## Audio y privacidad

- El micrófono se abre al pulsar F8 y se cierra al acabar la toma, antes del análisis.
- El sonido queda en la memoria del equipo durante la toma y uno o dos segundos de análisis. Al terminar, cancelar o fallar se sobrescriben la grabación, sus copias, el residuo y lo que recibe Silero. Los cálculos intermedios y las copias internas de las bibliotecas solo se liberan.
- Entre tomas quedan la respuesta de la sala, los niveles y los tiempos. Nada se escribe en disco.
- La ventana no lee el teclado para saber si tecleas. Solo atiende F8 y Esc.
- El resumen no contiene audio, nombres de equipos ni rutas.

## Límites

- Tres tomas por escenario sirven para elegir el siguiente paso, no para garantizar un porcentaje. Con 9 de 9, el fallo real aún podría rondar el 28 % (límite superior al 95 %).
- En la toma mixta, una detección tras HABLA es compatible con la voz, pero el teclado sigue sonando y también pudo causarla. La toma de teclado solo ayuda a valorarlo.
- Un cambio de ganancia del micrófono durante la toma, automático o no, deja parte de Serena sin restar y puede parecer una voz.
- Detecta actividad de voz. No sabe quién habla. Una televisión u otra persona también podrían activarlo.
- No mide si se conservan las palabras.
- «Voz normal» y «voz suave» dependen de cada persona. El resumen incluye su nivel.

## Estado

Integrada en la PR 18. **Serie física completada**, con las quince tomas evaluables y ninguna repetida. El candidato cumplió 9/9 con voz y 0/6 en los controles. Los otros tres métodos fallaron con el teclado. Es una sola serie en un escritorio, no una garantía. No se guardó audio.

La [18A.4](PRACTICA18A4.md) simula el mismo método por bloques, como llegaría en vivo.

En 16 series simuladas, con salas distintas y cinco condiciones, el candidato acertó todas las tomas con voz y no cortó en los controles. Los otros tres métodos fallaron en alguna condición, por el teclado o por la voz suave. Son salas y voces ideales. No predicen el resultado en un escritorio.
