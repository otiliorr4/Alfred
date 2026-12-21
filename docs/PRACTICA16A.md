# Práctica 16A · Primera conversación local

Una pulsación de F8 permite llamar a Alfred y hacerle una pregunta. Usa el [entorno de voz](VOZ.md) con Small y Serena instalados. La práctica no necesita conexión, clave de API ni cambios en la ventana habitual. Desde la raíz del repositorio ejecuta en PowerShell

```powershell
.\.venv\Scripts\python.exe src\practica16a.py
```

## Tres pasos

Comprueba que puedas oír las bocinas. Espera **Listo para empezar**. Al cargar se prepara el saludo en memoria con Serena sin activar los dispositivos. En cada fila pulsa **F8** una vez o usa **Iniciar**. Guarda silencio al principio y espera a que la pantalla te indique qué nombre decir. Si te adelantas, la frase también se analiza.

| Paso | Di el nombre | Al ver «Pregunta ahora» | Qué comprobar |
| --- | --- | --- | --- |
| 1 | Alfred | La hora. | Serena saluda y dice la hora del equipo. |
| 2 | «Alfred llegó temprano», de corrido | Guarda silencio | El intento debe terminar sin saludo ni segunda escucha. |
| 3 | Alfred | La fecha. | Serena saluda y dice el día de la semana, número y mes. |

Pronuncia el nombre aislado. «Alfredo» dicho solo también saluda, porque Small los confunde. Si Alfred lo reconoce, oirás «¿Sí, señor?». Espera a que termine y aparezca la señal para preguntar, sin pulsar otra tecla. También se admiten «¿Qué hora es?», «Dime la fecha» o «¿Me puedes decir la fecha?». La guía avanza al recibir la categoría esperada. Si falla, **F8** repite ese paso desde el nombre y **Saltar paso** permite continuar. Al terminar pulsa **Copiar resumen** antes de cerrar.

La barra **Nivel** muestra en pantalla la entrada que usa Windows y debe subir al hablar. **TE OIGO** aparece cuando el detector abre una frase, también con «Voz suave», y se mantiene hasta que la cierra. La barra muestra cualquier sonido. Si cambias de micrófono, cierra y vuelve a abrir la ventana. El nombre del dispositivo no pasa al resumen.

**Esc** con la ventana enfocada, minimizar o cerrar cancela todo el intento. Si se cancela durante el saludo, el micrófono no debe volver a abrirse para la pregunta. Si el controlador no confirma el cierre, se bloquea el reinicio. Cierra la ventana y revisa el indicador de Windows.

## Interpretación

- **Otro texto** en la llamada significa que Small produjo palabras que no coincidieron con el nombre aislado ni con las otras categorías de nombre. No se abrió la segunda escucha.
- Para diagnosticarlo, activa **Mostrar lo que oyó Small si falla** antes de F8 y usa solo frases de prueba. La opción empieza desactivada. Si se rechaza el nombre o la pregunta queda fuera de alcance, puede aparecer una vista de hasta 80 caracteres imprimibles durante 15 s. La etiqueta indica si era el nombre o la pregunta. Se borra al volver a iniciar, quitar la marca, pulsar Esc, minimizar o cerrar. La transcripción no pasa al historial, a la voz, a los registros ni al resumen. Si Small descarta el audio por baja confianza no hay texto que mostrar.

- El resumen conserva categorías, tiempos y niveles agregados de hasta 20 intentos en esta ventana. También cuenta los intentos cancelados, con error o sin confirmar el cierre, sin más detalle. El total se puede copiar aunque no haya otros resultados. Solo se copia al pulsar el botón. La frase reconocida, la hora y la fecha no aparecen en el resumen.
- Cada espera empieza al recibir la última trama activa y termina al arrancar el flujo de salida de Serena. Incluye el segundo de pausa, Small y la preparación de audio que corresponda. No mide cuándo se oyó por las bocinas. Comprueba personalmente si el saludo sonó natural, si pudiste preguntar a tiempo y si la respuesta fue correcta.
- «Alfredo» seguido de un saludo indica que Small escribió ese nombre y se aceptó como llamada. El resumen lo conserva para saber cuántas veces ocurre.
- El paso 2 se supera con «nombre dentro de una frase», «otro texto» o «voz dudosa». Solo indica que la frase llegó a Small y no hubo saludo. «Sin actividad» no lo supera.
- «Fuera de alcance» indica una frase distinta de las admitidas. Se explica el alcance en voz alta sin repetir la petición. «Cancela» durante la pregunta termina sin respuesta cuando se reconoce. Usa Esc para detener la reproducción.

## Si aparece «No te oí»

El detector no encontró voz con nivel suficiente y el resumen dice «sin actividad». Small no recibió ese audio. La pantalla añade un consejo según la causa.

| Qué ves | Qué significa | Qué hacer |
| --- | --- | --- |
| La barra no se mueve al hablar | No llega tu voz | Revisa en Windows la entrada predeterminada y su volumen. Reabre la ventana. |
| La barra sube sin llegar a «TE OIGO» | Puede faltar nivel, duración o que Silero la reconozca como voz | Mira el resumen, acércate o marca **Voz suave**. |
| La barra sube y la pantalla dice «Oí ruido, pero no una voz clara» | Hubo sonido fuerte que no parecía voz | Acércate y repite. |
| «TE OIGO» y después «No reconocí» | Small recibió la frase y no distinguió el nombre | Activa la vista de lo que oyó Small. |
| «Solo oí un golpe» | Hubo sonidos de menos de 200 ms | Repite. Comprueba si «TE OIGO» aparece al hablar. |

El resumen muestra el máximo por trama, el umbral normal y los milisegundos fuertes que se alcanzaron. Un pico aislado puede quedar por debajo de los 80 ms necesarios. Esos 80 ms no tienen que ser seguidos. Se suman dentro de 400 ms mientras Silero siga oyendo la misma voz, porque el nivel baja entre sílabas.

Marca **Voz suave** antes de F8. Esta prueba opcional añade otra vía de apertura para el nombre y la pregunta. Conserva la normal de 80 ms a 10 dB sobre el fondo. La alternativa exige 120 ms a 7 dB sobre el fondo, sumados del mismo modo. Ninguna baja de −65 dBFS. Se mantiene el criterio de cierre. No se modifica el reconocimiento del nombre ni se añade otra escucha.

1. Espera «Di Alfred ahora» y llámalo con naturalidad. Si saluda, espera «Pregunta ahora» y di «Dime la hora».
2. En otro intento di «Alfred llegó temprano a la reunión», bajando la voz al final. No debe saludar.
3. En otro intento teclea sin hablar. Tampoco debe saludar. Copia el resumen. Si la guía repite un paso, puedes seguir con los controles igualmente.

«Apertura suave» señala qué regla se cumplió primero. No demuestra que la regla normal hubiera fallado después. En simulación, la alternativa recuperó un tono 8 dB por encima del fondo y descartó golpes separados de 40 ms. El tramo completo debe durar al menos 200 ms, como en el modo normal. Con Silero, solo la voz puede abrirla. Falta comprobar la voz y el teclado reales.

## Si falla el nombre o la fecha

Cada escucha termina con el primer tramo de 200 ms o más. Los sonidos más cortos se ignoran sin abrir otra escucha ni ampliar los ocho segundos. Un ruido largo que no parece voz tampoco la agota y el resumen lo cuenta como «ruido sin voz». Una tos o la voz de otra persona todavía pueden agotarla. Si se rechaza, el resumen muestra el inicio y la duración de la actividad. El tiempo empieza en cero al abrir **cada escucha**. La del nombre incluye un segundo de medición del fondo, que también se analiza. La de la pregunta comienza tras el saludo. La duración incluye pausas internas y excluye los márgenes de audio y el silencio de cierre.

Por ejemplo, «actividad (nombre) desde 1.20 s · duración 0.30 s» indica un sonido que empezó unos 200 ms después de medir el fondo. Un inicio cercano a cero solo indica que el sonido comenzó casi al abrir la entrada. Si todavía no habías hablado, pudo adelantarse un ruido. Si ya hablabas, mira la vista temporal antes de pulsar F8. Los tiempos por sí solos no identifican la fuente. También aparecen para una mención, un rechazo esperado. Sin tramo completo no hay tiempos de actividad.

Activa la vista y haz los tres pasos de la guía. Al terminar puedes seguir usando F8. Haz dos llamadas más, una con «¿Qué día es hoy?» y otra con «¿Qué día era hoy?». Ambas deben dar la fecha. Copia el resumen y, si hubo fallos, indica si el sonido precedió a tu voz. Omite cualquier transcripción ajena a la prueba.

## Detector de voz

Una trama solo cuenta como sonido si supera el umbral de nivel y Silero la considera voz. Silero es un modelo pequeño incluido en `faster-whisper`. Funciona en la CPU, analiza ventanas de 32 ms mientras escuchas y conserva solo su estado y menos de una ventana de audio. Entra en voz con una puntuación de 0.5 y sale por debajo de 0.35. Cada escucha empieza de cero. Como confirma la voz algo después de que empiece, el recorte incluye 400 ms previos en lugar de 200. También incluye el segundo completo de espera, por si la frase continúa con una voz que Silero no reconoció. Small recibe el audio original, con el ruido que coincida con la frase.

Silero no sabe quién habla. Una conversación cercana o la tele siguen contando como voz. La protección es que el nombre vaya solo, y un micrófono cercano ayuda. Si el detector falla, el intento se descarta con un aviso.

Una llamada debe durar como máximo 1.2 s de voz. Si Small solo escribe «Alfred» o «Alfredo» en un tramo más largo, se trata como «voz dudosa» y no hay saludo. Así se descartan muchas menciones con el final débil, pero no todas. El límite solo ve la voz detectada. También rechazaría una llamada muy arrastrada.

## Confusiones admitidas

Con tu voz, Small escribió varias veces «Alfredo» al oír «Alfred». En una simulación bastó una vocal débil tras la «d» para que lo hiciera en 8 de 9 audios. También escribió «Laura» en 3 de 9 «La hora» y «qué día soy» en 2 de 2 «¿Qué día es hoy?». El margen final del recorte no influyó. Los 33 audios comparados dieron el mismo texto con 300 ms y con un segundo.

La 16A acepta esas tres confusiones, solo como frase completa. En la pregunta, eso significa que no queda nada más tras quitar los signos, un «Alfred» inicial y un «por favor» al principio o al final. «Alfred, Laura» y «Laura, por favor» dan la hora. «Dime Laura» no. El resumen distingue «hora directa» de «hora por confusión admitida» sin guardar la frase.

| Small escribe | Se entiende como |
| --- | --- |
| Alfredo | la llamada |
| Laura, después del saludo | la hora |
| qué día soy, después del saludo | qué día es hoy |

A cambio, llamar a una persona llamada Alfredo también provoca el saludo. Solo abre la segunda escucha, que únicamente puede consultar el reloj. No se aceptan otros nombres parecidos. Las prácticas 14 y 15 mantienen el nombre exacto.

Con Small real y audio sintético, 5 de 5 diálogos terminaron en la hora o la fecha pedida, tres de ellos con una «d» final marcada. Ninguna de 9 menciones, con «Alfred» o «Alfredo», provocó el saludo. Falta comprobarlo con voz real.

## Alcance y privacidad

Una entrada dura como máximo ocho segundos de captura. La primera mide el fondo durante un segundo con el percentil 35 del nivel, para que una voz adelantada no suba el umbral. Ese segundo queda en memoria hasta terminar la medición y se analiza como el resto. Se ignoran hasta 500 ms de ceros al arrancar. Los niveles del detector se miden entre 200 y 4000 Hz, porque el retumbo de los ventiladores queda casi todo por debajo. Small recibe el audio sin filtrar. Una frase termina tras un segundo por debajo del umbral de cierre. El ruido que no es voz no impide cerrar. Solo una llamada aislada aceptada permite reproducir el saludo. La captura queda cerrada durante la salida. Tras el saludo se esperan 250 ms y se abre una segunda entrada con el umbral del mismo intento. Evita hablar durante el saludo. No se puede interrumpir a Serena con la voz.

Small analiza el recorte completo sin pistas. No se aceptan finales incompletos. La segunda frase se compara con una lista cerrada. La única herramienta disponible es `obtener_fecha_hora`, sin argumentos, a través de `tools.execute`. La respuesta se construye a partir de la evidencia del reloj de Windows. No hay chat, memoria persistente, apertura de programas ni escucha permanente. Nadie obtiene permisos por pronunciar un nombre.

## Límites conocidos

- Silero distingue voz de ruido, pero no reconoce a la persona. Una voz de fondo o la tele pueden consumir la escucha o, si dicen solo el nombre, provocar el saludo.
- «Alfredo» dicho solo también saluda.
- Una mención con el final casi inaudible puede abrir la pregunta.
- Hablar antes de «Pregunta ahora» pierde el principio de la frase.
- La espera hasta el saludo o la respuesta incluye un segundo de pausa y el cálculo de Small en la CPU.
- Son pocas tomas físicas de una sola persona. No permiten estimar una tasa de aciertos.

## Verificación

La revisión de Codex mostró que la segunda escucha podía perder «La hora», «Dime la hora» y «La fecha» antes de Small. Silero oía voz en toda la frase, pero se exigían 80 ms seguidos sobre el umbral y la cuenta se reiniciaba en cada bajada entre sílabas. Ahora se suman dentro de la misma voz. No se bajó ningún umbral ni se añadió vocabulario. La simulación usa 24 audios de seis preguntas con la voz de Serena, en modo normal.

| Voz sobre el umbral | Antes | Ahora |
| --- | --- | --- |
| 0 dB | 0 | 2 |
| 3 dB | 13 | 23 |
| 6 dB | 21 | 24 |
| 10 dB | 23 | 24 |
| 20 dB | 24 | 24 |

Con trastes, golpes, teclado, licuadora, ventilador y otra voz tras una puerta no pasó más ruido que antes. Las llamadas con un ventilador 10 dB por debajo de la voz subieron de 9 a 12 de 12. La pregunta conserva el umbral de la llamada. Volver a medirlo solo ayudaría a una voz casi igual al umbral y dejaría entrar voces de fondo. Hablar antes de «Pregunta ahora» todavía pierde el principio. Al empezar 0.3 s antes se conservaron 15 de 24 frases.

Queda un límite conocido. En la simulación de Codex, «Alfred llegó temprano» y «Alfredo llegó temprano» con la segunda parte 32 dB más débil abren la segunda escucha, con tramos de 440 y 460 ms. Con 25 dB menos se rechazan. Por eso «Alfredo» solo se tolera en la 16A, con F8 y el reloj. No debe trasladarse a la escucha continua ni a otras herramientas.

En la primera serie física con las confusiones admitidas, los tres pasos salieron como se esperaba. Small escribió «Alfredo» en las dos llamadas y ambas respondieron. La voz superó el umbral entre 20 y 33 dB. Esa serie es anterior al cambio de apertura.

La persona propietaria repitió la prueba física con el cambio de apertura y el micrófono USB, y dio el resultado por bueno. Codex también completó una revisión independiente satisfactoria. No se registraron cifras de esa última serie.

Las series y simulaciones siguientes son anteriores a las confusiones admitidas. Entonces «Alfredo» se rechazaba y era el control del paso 2.

Se probó a exigir 6 o 10 dB más para abrir. Las voces de fondo simuladas siguieron abriendo casi siempre y se perdieron llamadas débiles, así que se conserva el umbral.

Se comparó el detector anterior con el actual en una simulación con la voz de Serena, 16 llamadas por caso y ruidos sintéticos 20 o 10 dB por debajo de la voz. Se cuenta como correcta una frase separada en su sitio.

| Ruido | Antes, 20 / 10 dB | Con Silero, 20 / 10 dB |
| --- | --- | --- |
| Sin ruido añadido | 16 | 16 |
| Trastes | 0 / 0 | 16 / 16 |
| Golpes | 1 / 0 | 16 / 15 |
| Teclado | 0 / 0 | 16 / 16 |
| Licuadora que se enciende | 0 / 0 | 16 / 16 |
| Ventilador constante | 16 / 14 | 16 / 12 |
| Otra voz tras una puerta | 1 / 1 | 4 / 3 |

Con el recorte de 200 ms, Small dudó en 2 de 8 llamadas sin ruido. Con 400 ms aceptó las 8. En la comprobación final Small aceptó 20 de 20 llamadas y clasificó «Alfredo» 12 de 12 veces. En una simulación previa con el tono de voz alterado, Small confundió varias veces «Alfredo» con «Alfred», también con el detector anterior. Al llegar más frases a Small, hay más ocasiones para esa confusión. Es una voz sintética y los ruidos son aproximaciones.

La revisión independiente reprodujo una falsa activación. «Alfred llegó temprano a la reunión», con el final 21 dB más débil, se recortaba y Small escribía solo el nombre. Tras la corrección se rechaza. En simulación se descartaron 6 de 6 menciones con el final 10 o 21 dB más débil. Con 25 dB todavía saludaron 2 de 3, porque Silero no reconoce como voz un final tan bajo. Los resultados de la tabla de ruidos no cambiaron.

Con la puerta cerrada, una serie física anterior a Silero dio hora, «Alfredo», una llamada dudosa y fecha. La voz superó el umbral entre 28 y 40 dB.

Con Silero, la primera serie física dio los tres resultados esperados, hora, «Alfredo» sin saludo y fecha. Se ignoraron 0.46 s de ruido sin voz en el segundo intento. La persona usó una voz algo más alta de lo normal. Faltan la voz habitual y el ruido doméstico con la puerta abierta. Tres intentos no permiten estimar una tasa de aciertos.

Dos tomas físicas simultáneas con el comparador de micrófonos midieron el problema. El integrado captó 17 a 18 dB más de ruido que el USB con casi el mismo nivel de voz. Su contraste subía de 14 a unos 30 dB al medir solo la banda de voz. El detector anterior separó 1 de 10 frases del integrado y 6 de 10 del USB, y casi todos los fallos fueron por no detectar la pausa. Con niveles parecidos en simulación, la conversación completa con Whisper Base pasó de 2 a 9 de 9 en el integrado. Con un ruido que sube 10 dB tras medirlo pasó de 0 a 6 de 9 en el USB. Si el ruido queda a menos de 20 dB de la voz todavía puede impedir el cierre. Esa regla de 20 dB se retiró de la 16A al añadir Silero. La práctica 15 conserva su detector.

En una conversación simulada con la voz de Serena y Whisper Base, hablar 0.2 s después de abrir pasó de 0 a 9 respuestas correctas de 9. Con un clic de 90 ms antes de cada frase o una cola de 150 ms del saludo pasó de 0 a 8. «Alfredo» se rechazó en 18 de 18. La práctica 15 conserva su detector. A cambio, una conversación lejana simulada llega a Small con más frecuencia, 97 de 100 tomas en lugar de 68, y depende del rechazo del nombre exacto. Faltan Small, la voz y el micrófono reales.

En la segunda serie física hubo respuesta de hora, rechazo de «Alfredo», una llamada clasificada como «otro texto» y una pregunta fuera de alcance. Una prueba automática con dos señales separadas confirmó que la 16A cerraba tras la primera, aunque durara 100 ms, y la 15 procesaba ambas. Ahora la 16A ignora los sonidos de menos de 200 ms. Queda por comprobar si este mecanismo explica los fallos reales.

En la primera serie física, dos intentos terminaron en «otro texto». En el tercero hubo saludo y la pregunta quedó fuera de alcance. El resumen original no permite recuperar las palabras transcritas. En un ensayo sintético separado Small confundió «¿Qué día es hoy?» con «¿Qué día soy?». También se reprodujo un rechazo del analizador ante «¿Me puedes decir la fecha?» correctamente transcrito.

Tras ampliar las preguntas y añadir la vista opcional, se probó con Tk oculto, Small, Serena y dispositivos simulados a 44.1 kHz. Una frase ajena al nombre mantuvo el primer paso y mostró el diagnóstico. Luego «La hora» y «La fecha» produjeron las respuestas esperadas y «Alfredo» terminó en silencio. Falta identificar qué transcribe Small cuando omite una llamada real.
