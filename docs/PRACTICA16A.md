# Práctica 16A · Primera conversación local

Una pulsación de F8 permite llamar a Alfred y hacerle una pregunta. Usa el [entorno de voz](VOZ.md) con Small y Serena instalados. La práctica no necesita conexión, clave de API ni cambios en la ventana habitual. Desde la raíz del repositorio ejecuta en PowerShell

```powershell
.\.venv\Scripts\python.exe src\practica16a.py
```

## Tres pasos

Comprueba que puedas oír las bocinas. Espera **Listo para empezar**. Al cargar se prepara el saludo en memoria con Serena sin activar los dispositivos. En cada fila pulsa **F8** una vez o usa **Iniciar**. Guarda silencio al principio y espera a que la pantalla te indique qué nombre decir.

| Paso | Di el nombre | Al ver «Pregunta ahora» | Qué comprobar |
| --- | --- | --- | --- |
| 1 | Alfred | La hora. | Serena saluda y dice la hora del equipo. |
| 2 | Alfredo | Guarda silencio | El intento debe terminar sin saludo ni segunda escucha. |
| 3 | Alfred | La fecha. | Serena saluda y dice el día de la semana, número y mes. |

Pronuncia el nombre aislado. Si Alfred lo reconoce, oirás «¿Sí, señor?». Espera a que termine y aparezca la señal para preguntar, sin pulsar otra tecla. También se admiten «¿Qué hora es?», «Dime la fecha» o «¿Me puedes decir la fecha?». La guía avanza al recibir la categoría esperada. Si falla, **F8** repite ese paso desde el nombre y **Saltar paso** permite continuar. Al terminar pulsa **Copiar resumen** antes de cerrar.

**Esc** con la ventana enfocada, minimizar o cerrar cancela todo el intento. Si se cancela durante el saludo, el micrófono no debe volver a abrirse para la pregunta. Si el controlador no confirma el cierre, se bloquea el reinicio. Cierra la ventana y revisa el indicador de Windows.

## Interpretación

- **Otro texto** en la llamada significa que Small produjo palabras que no coincidieron con el nombre aislado ni con las otras categorías de nombre. No se abrió la segunda escucha.
- Para diagnosticarlo, activa **Mostrar lo que oyó Small si falla** antes de F8 y usa solo frases de prueba. La opción empieza desactivada. Si se rechaza el nombre o la pregunta queda fuera de alcance, puede aparecer una vista de hasta 80 caracteres imprimibles durante 15 s. La etiqueta indica si era el nombre o la pregunta. Se borra al volver a iniciar, quitar la marca, pulsar Esc, minimizar o cerrar. La transcripción no pasa al historial, a la voz, a los registros ni al resumen. Si Small descarta el audio por baja confianza no hay texto que mostrar.

- El resumen conserva categorías, tiempos y niveles agregados de hasta 20 intentos en esta ventana. Solo se copia al pulsar el botón. La frase reconocida, la hora y la fecha no aparecen en el resumen.
- Cada espera empieza al recibir la última trama activa y termina al arrancar el flujo de salida de Serena. Incluye el segundo de pausa, Small y la preparación de audio que corresponda. No mide cuándo se oyó por las bocinas. Comprueba personalmente si el saludo sonó natural, si pudiste preguntar a tiempo y si la respuesta fue correcta.
- «Alfredo» en la segunda fila indica que se reconoció el nombre parecido. «Sin actividad» o «voz dudosa» tampoco activan el saludo, pero no demuestran que Small distinguiera los dos nombres.
- «Fuera de alcance» indica una frase distinta de las admitidas. Se explica el alcance en voz alta sin repetir la petición. «Cancela» durante la pregunta termina sin respuesta cuando se reconoce. Usa Esc para detener la reproducción.

## Si aparece «sin actividad»

El detector no encontró suficiente sonido sostenido tras la calibración. Small no recibió ese audio. El resumen muestra el máximo por trama después de calibrar, el umbral normal y los milisegundos consecutivos que se alcanzaron. Un pico fuerte aislado puede quedar por debajo de los 80 ms necesarios.

Marca **Voz suave** antes de F8. Esta prueba opcional añade otra vía de apertura para el nombre y la pregunta. Conserva la normal de 80 ms a 10 dB sobre el fondo. La alternativa exige 120 ms continuos a 7 dB sobre el fondo. Ninguna baja de −65 dBFS. Se mantiene el criterio de cierre. No se modifica el reconocimiento de «Alfred» ni se añade otra escucha.

1. Espera «Di Alfred ahora» y llámalo con naturalidad. Si saluda, espera «Pregunta ahora» y di «Dime la hora».
2. En otro intento di solo «Alfredo». No debe saludar.
3. En otro intento teclea sin hablar. Tampoco debe saludar. Copia el resumen. Si la guía repite un paso, puedes seguir con los controles igualmente.

«Apertura suave» señala qué regla se cumplió primero. No demuestra que la regla normal hubiera fallado después. En simulación, la alternativa recuperó un tono 8 dB por encima del fondo y descartó golpes separados de 40 ms. Un ruido sostenido también puede abrirla. Falta comprobar la voz y el teclado reales.

## Si falla el nombre o la fecha

Cada escucha termina con el primer tramo completo. Si se rechaza, el resumen muestra el inicio y la duración de la actividad. El tiempo empieza en cero al abrir **cada escucha**. La del nombre incluye un segundo de calibración. La de la pregunta comienza tras el saludo. La duración incluye pausas internas y excluye los márgenes de audio y el silencio de cierre.

Por ejemplo, «actividad (nombre) desde 1.20 s · duración 0.10 s» indica un sonido que empezó unos 200 ms después de la calibración. Si todavía no habías hablado, pudo adelantarse un ruido. Si ya hablabas, mira la vista temporal antes de pulsar F8. Los tiempos por sí solos no identifican la fuente. También aparecen para «Alfredo», un rechazo esperado. Sin tramo completo no hay tiempos de actividad.

Activa la vista y haz los tres pasos de la guía. Al terminar puedes seguir usando F8. Haz dos llamadas más, una con «¿Qué día es hoy?» y otra con «¿Qué día era hoy?». Ambas deben dar la fecha. «¿Qué día soy?» se sigue rechazando. Copia el resumen y, si hubo fallos, indica si el sonido precedió a tu voz. Omite cualquier transcripción ajena a la prueba.

## Alcance y privacidad

Una entrada dura como máximo ocho segundos de captura. La primera mide el fondo durante un segundo. Solo una llamada aislada aceptada permite reproducir el saludo. La captura queda cerrada durante la salida. Tras el saludo se esperan 250 ms y se abre una segunda entrada con el umbral del mismo intento. Evita hablar durante el saludo. No se puede interrumpir a Serena con la voz.

Small analiza el recorte completo sin pistas. No se aceptan finales incompletos. La segunda frase se compara con una lista cerrada. La única herramienta disponible es `obtener_fecha_hora`, sin argumentos, a través de `tools.execute`. La respuesta se construye a partir de la evidencia del reloj de Windows. No hay chat, memoria persistente, apertura de programas ni escucha permanente. Nadie obtiene permisos por pronunciar un nombre.

## Verificación

En la segunda serie física hubo respuesta de hora, rechazo de «Alfredo», una llamada clasificada como «otro texto» y una pregunta fuera de alcance. Una prueba automática con dos señales separadas confirma que la 16A cierra tras la primera y la 15 procesa ambas. Queda por comprobar si este mecanismo explica los fallos reales.

En la primera serie física, dos intentos terminaron en «otro texto». En el tercero hubo saludo y la pregunta quedó fuera de alcance. El resumen original no permite recuperar las palabras transcritas. En un ensayo sintético separado Small confundió «¿Qué día es hoy?» con «¿Qué día soy?». También se reprodujo un rechazo del analizador ante «¿Me puedes decir la fecha?» correctamente transcrito.

Tras ampliar las preguntas y añadir la vista opcional, se probó con Tk oculto, Small, Serena y dispositivos simulados a 44.1 kHz. Una frase ajena al nombre mantuvo el primer paso y mostró el diagnóstico. Luego «La hora» y «La fecha» produjeron las respuestas esperadas y «Alfredo» terminó en silencio. Falta identificar qué transcribe Small cuando omite una llamada real.
