# Práctica 13 · Interrumpir a Serena

Queremos saber si una regla local de volumen y duración permite detener una lectura cuando hablas sin que el propio altavoz o el teclado la interrumpan. El resultado depende del volumen, la distancia, la habitación y el procesamiento del micrófono. El detector no reconoce la palabra «espera», no identifica hablantes y no cancela el eco.

## Preparación

Usa los altavoces y el micrófono integrados en la laptop, con un volumen cómodo que se mantenga fijo. Evita audífonos para esta primera medición del eco. Mantén la misma posición en todas las tomas. Con el [entorno de voz](VOZ.md) y Serena instalada, ejecuta desde la raíz en PowerShell.

```powershell
.\.venv\Scripts\python.exe src\practica13.py
```

Al abrir se sintetiza una sola frase en memoria, sin reproducirla ni abrir el micrófono. Espera el aviso y pulsa **F8** o **Iniciar** una vez por toma. Guarda silencio durante el inicio. El micrófono se cierra al terminar cada intento. **Esc** cancela, y cerrar la ventana solicita detener la toma. No hay escucha en segundo plano, transcripción, conexión al chat ni ejecución de órdenes.

| Toma | Qué hacer | Qué esperamos |
| --- | --- | --- |
| 1 · Calibración | Escucha sin hablar ni teclear | Serena termina. Esta toma fija la referencia |
| 2 · Silencio | Sigue sin hablar ni teclear | Serena termina sin interrumpirse |
| 3 · Voz | Al ver **AHORA**, di «Alfred, espera» una vez con tu volumen habitual | Serena se detiene |
| 4 · Teclado | Al ver **AHORA**, teclea ASDF varias veces sin hablar | Serena sigue hablando |
| 5 · Voz | Repite la toma 3 | Serena se detiene |

Conserva también los resultados inesperados. Usa **Repetir última** si hubo una distracción. Si cambia la salida o el volumen, vuelve a abrir la práctica para calibrar otra vez. Al final, pulsa **Copiar resumen**. Indica si se oyó la frase y si los cortes coincidieron con tu intervención. Si falla la apertura, revisa el permiso de micrófono y selecciona la entrada y salida integradas en Windows antes de volver a abrir.

## Medidas y límites

- **Fondo** es el nivel central de 40 tramas de 20 ms antes de reproducir la frase. **Sostenido** es el mayor nivel que mantienen al menos seis de ocho tramas consecutivas durante la reproducción. Los niveles están en dBFS.
- **Umbral** toma el máximo entre −65 dBFS, el fondo actual más 10 dB y la referencia de la primera lectura más 3 dB. Los márgenes son provisionales. La primera toma nunca corta por nivel.
- El corte se decide cuando se alcanza el umbral. El tiempo indicado se cuenta desde el inicio de la salida en el flujo de audio. La señal visual se solicita a los 1.50 s en las tomas 3 a 5. El reloj del flujo excluye el retardo de pantalla y de los dispositivos. El resumen no mide la latencia desde el inicio real de tu voz.
- Un ruido sostenido también puede cortar. Un volumen alto de Serena puede ocultar una voz suave. Un control positivo accidental o una interrupción omitida sirven para decidir si hace falta un detector distinto.
- La toma usa una entrada y una salida simultáneas con frecuencia común. El audio entrante solo se usa para calcular niveles. Ninguna muestra del micrófono se envía a las bocinas, se guarda en archivos ni se incluye en el resumen.

## Primera medición en vivo

Serena completó la calibración y el control de silencio. Con el umbral de −40.1 dBFS hubo cortes a los 2.44 y 2.20 s en las tomas de voz. Se percibieron al comenzar a hablar, prácticamente en la primera vocal. Los tiempos están referidos al inicio de la reproducción. No miden cuánto tardó en responder a la voz.

El teclado también cortó la lectura a los 4.80 s de un guion de 5.76 s. Su nivel sostenido (−37.3 dBFS) quedó a solo 0.5 dB de la primera intervención (−36.8 dBFS). Por eso se mantiene el umbral original mientras se comparan otros criterios.

## Práctica 13B

Desde la misma carpeta y con el mismo entorno, ejecuta `.\.venv\Scripts\python.exe src\practica13b.py`. Usa las bocinas integradas, el mismo volumen y la misma distancia. Sigue las cinco tomas de la tabla anterior. En la cuarta, teclea como en la primera prueba hasta que termine la frase.

**Serena termina siempre.** El objetivo es comparar los posibles cortes de tres criterios sobre la misma entrada. F8 abre cada toma y Esc la descarta. Pulsa **Copiar resumen** al terminar.

| Criterio | Qué se exige |
| --- | --- |
| 6/8 | El nivel supera o iguala el umbral en al menos seis de las últimas ocho tramas de 20 ms |
| 6/8 + VAD | Además, las dos últimas ventanas completas de Silero, de 32 ms, tienen puntuación de voz de al menos 0.5 |
| 8/8 | Las ocho tramas alcanzan el umbral, sin exigir VAD |

La 13B mantiene en RAM el audio del micrófono durante la lectura. Al cerrar el flujo, lo convierte a 16 kHz y aplica Silero VAD incluido en `faster-whisper`. No usa el reconocedor de texto. El resumen incluye la fracción de ventanas clasificadas como voz durante la lectura y el primer instante de corte simulado de cada regla. Un corte previo a la señal de las últimas tres tomas se marca como «previo». El porcentaje VAD incluye la voz que vuelve de las bocinas. No representa la probabilidad de que esté hablando una persona concreta. La comparación excluye los costes de ejecución en vivo.

### Resultados de la 13B con micrófono y bocinas

Las cinco lecturas llegaron al final, como requiere la comparación. La primera fijó una referencia de −42.0 dBFS. La tabla muestra los cortes que se habrían producido, en segundos desde el inicio de la salida.

| Toma | Ventanas con voz según Silero | 6/8 | 6/8 + VAD | 8/8 |
| --- | ---: | ---: | ---: | ---: |
| 1 · Calibración | 83 % | — | — | — |
| 2 · Silencio | 82 % | Sin corte | Sin corte | Sin corte |
| 3 · Voz | 81 % | 2.00 s | 2.00 s | 2.04 s |
| 4 · Teclado | 47 % | Sin corte | Sin corte | Sin corte |
| 5 · Voz | 86 % | 2.02 s | 2.02 s | Sin corte |

**Decisión provisional.** Conservar 6/8 como referencia del experimento en vivo. Silero coincidió con el criterio original en todas las decisiones. El 82 % de ventanas con voz cuando la persona guardó silencio es compatible con la voz de Serena captada por el micrófono. Exigir 8/8 retrasó la primera detección 40 ms y omitió la segunda.

El falso corte por teclado de la 13 no se reprodujo en la 13B ni siquiera con el criterio original. Queda pendiente comprobarlo en distintas condiciones antes de integrar la interrupción en la conversación. No se justifica añadir Silero ni endurecer el umbral a partir de esta serie.
