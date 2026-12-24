# Práctica 18A.5 · ¿Cuándo te habría oído Alfred?

La [18A.4](PRACTICA18A4.md) simuló el detector por bloques. Aquí escucha de verdad, con el micrófono y las bocinas, y la ventana muestra **en el momento** cuándo habría interrumpido a Serena.

**Solo observa.** Serena siempre termina la frase, también cuando se te detecta. No transcribe, no usa la red, no guarda audio, no cambia el volumen de Windows y no está conectada a la [práctica 17](PRACTICA17.md) ni al chat.

## Hacer la prueba

Con el [entorno de voz](VOZ.md), Serena y Silero instalados:

```powershell
.\.venv\Scripts\python.exe src\practica18a5.py
```

1. Elige el micrófono USB y las bocinas. Pon un volumen algo mayor de lo habitual y no lo cambies después.
2. Lee la consigna y pulsa F8. El micrófono se abre solo durante esa toma, unos once segundos.
3. Sigue la señal grande: **TECLEA** o **HABLA**. Los dos avisos pequeños informan de los detectores y no piden nada.
4. Al terminar las 14 tomas, pulsa «Copiar resumen».

Esc, minimizar o cerrar cancelan la toma. Repite una solo si te distrajiste o falló el audio. **Que no se te detecte también es un resultado.** Si cambias de volumen, sitio o equipos, reinicia la serie.

| Tomas | Qué haces |
| --- | --- |
| 1 y 2 | Silencio. Ajustan la resta del eco y fijan el umbral, igual que en la 18A.3 |
| 3 a 12 | Dos rondas de silencio, voz normal, voz suave, teclado, y teclado con voz, en distinto orden. Una frase por ronda |
| 13 | Voz normal, con HABLA nada más empezar Serena |
| 14 | Voz normal, con HABLA a los 0.7 s de su voz |

## Los dos detectores

Los dos son el de la 18A.4, sin cambios en el candidato ni en los umbrales. Reciben exactamente los mismos bloques de 20 ms de una sola captura.

| Aviso | Segundos de Serena para alinear | Papel |
| --- | --- | --- |
| **300 ms** | 0.3, y escucha en cuanto puede | Candidato provisional |
| **1.5 s** | 1.5, como en la 18A.3 | Referencia |

| Estado en pantalla | Significado |
| --- | --- |
| En espera | Serena aún no se oye |
| Alineando | Busca el retardo de esta apertura del audio. Todavía no escucha |
| Escuchando | Evalúa cada bloque |
| Primera detección | Aquí habría interrumpido. No dice si es un acierto ni quién habló |
| Terminado | Evaluó la frase completa sin detectar nada |
| Sin alineación | No reconoció a Serena. No escucha en esa frase y no se reintenta |
| Otro texto con ▲ | Un fallo, con su nombre |

El balance aparece solo al final, también en la copia parcial, que sí incluye el ritmo y los fallos.

## Cómo funciona

- **La función de audio solo mueve bloques.** Entrega a Serena, copia el micrófono en una cola y anota fallos. No calcula ni espera.
- **Cada detector tiene su hilo**, su memoria de Silero y su posición en la cola. Con un solo hilo, la alineación de 1.5 s retrasaba al otro. En una medición, su p99 pasó de unos 3 a 25 ms.
- **La cola guarda un segundo**, 50 bloques. La mayor espera medida fue de siete. En un arranque en frío de un ensayo anterior, el equipo se detuvo unos 0.7 s, y eso también cabe. Si un detector se atrasa más, lo sabe, se detiene como «cola desbordada» y no inventa lo que falta. La captura y el otro detector siguen.
- **Perder un bloque** termina los dos detectores, porque rellenarlo desplazaría el eco. Serena sigue hasta el final.
- **Python no limpia su memoria durante la toma.** Una limpieza completa tarda de 13 a 33 ms y detiene todos los hilos. Un bloque dura 20. Se hace después.
- Los detectores no conocen el escenario ni las señales. Solo cuándo acaba la frase que se reproduce.

## Qué cuenta

La puntuación es la de la 18A.3: acierto, prematura, por teclado previo, ambigua, omisión, sin corte y falso corte. Se añade **aviso tardío**: la decisión salió cuando Serena ya había terminado y no habría servido.

- Una primera detección **no se retira**, aunque después falle el audio. El resumen añade el fallo.
- Sin detección, una toma solo vale si ese detector evaluó la frase hasta el final. Si no, es **no evaluable**, nunca un control correcto ni una omisión.
- Si falla el audio antes de que nadie decida, la toma se descarta y se repite. Tras un cierre sin confirmar hay que reabrir la práctica. Pasa con bloques perdidos, señal en ceros, saturación, una señal mostrada con más de 0.3 s de retraso o un cierre sin confirmar.
- La falta de alineación, un fallo de Silero o de un detector no se repiten. Son resultados.

El objetivo exploratorio de cada detector es **6/6 con voz y 0/4 falsos cortes**, con sus diez tomas principales sin ningún fallo y los avisos a tiempo. Las dos tempranas van aparte.

### Tiempos del resumen

| Medida | Qué es |
| --- | --- |
| Muestras listas | Desde el final del sonido que decide hasta que llega el último bloque necesario |
| Emitido | Lo anterior y el tiempo de cálculo y de cola |
| Pintado | Lo anterior y lo que tarda la ventana en mostrarlo |
| Atraso y cola | Cuánto espera cada bloque, y si el detector estaba al día en su último segundo |

Los tiempos cuentan muestras de audio, con pasos de 20 ms, y el cálculo usa el reloj del equipo. No incluyen el retardo del micrófono y su controlador ni el refresco de la pantalla. El tiempo desde HABLA incluye tu reacción.

### Nivel del eco

En las tomas con Serena sola, y antes de la primera señal en las demás, se compara el eco que llega con el previsto en la calibración. El resumen da la diferencia en dB, un margen aproximado y el segundo que más se aparta. Es solo diagnóstico: no cambia el filtro, el umbral ni ninguna decisión. **No distingue** si cambió el micrófono, las bocinas o la posición.

## Audio y privacidad

- El micrófono está cerrado al empezar y entre tomas. La ventana dice «en uso» o «cerrado». Si el sistema no confirma el cierre, también al cancelar o minimizar, dice **«cierre sin confirmar»** y lo mantiene. La toma no cuenta, salvo que ya hubiera una detección, que se conserva con el fallo. Desde ahí no se abre otra toma: copia el resumen, cierra la práctica y vuelve a abrirla. Nada de lo que puede hacer la ventana confirmaría después ese cierre.
- Los equipos se buscan por nombre y sistema de audio antes de cada toma. Si falta uno o su nombre se repite, no se abre ninguno. Nunca se cambia a otro micrófono.
- En las tomas con detectores no se guarda la toma completa, solo la cola de un segundo y la memoria de cada detector. Se sobrescriben al terminar, cancelar o fallar. Las dos de preparación se analizan completas y se borran, como en la 18A.3. Las copias internas de las bibliotecas solo se liberan.
- La ventana solo atiende F8 y Esc. No lee lo que tecleas.
- El resumen no contiene audio, nombres de equipos, rutas ni textos.

## Resultados simulados

Cinco series completas en tiempo real, con la ventana, Serena y Silero reales. El equipo de audio, la sala, el ruido y la persona eran simulados. La persona respondía 0.4 s después de ver cada señal.

| Serie | 300 ms | 1.5 s |
| --- | --- | --- |
| Nivel estable, 3 series, a 48 y 44.1 kHz | 18/18 con voz, 0/12 falsos cortes | 18/18, 0/12 |
| Ganancia −3 dB a mitad de la frase, 48 kHz | 6/6, **1/4 falsos** | 6/6, **1/4 falsos** |
| Ganancia −6 dB a mitad de la frase, 44.1 kHz | 6/6, **3/4 falsos** | 6/6, **2/4 falsos** |
| Tomas tempranas de las cinco series | 10/10 detectadas | 10/10 sin alineación |

- **Serena se entregó completa** en las 70 tomas, muestra a muestra, también cuando hubo detección.
- **Avisos.** El último bloque necesario llegó 40 ms después del sonido que decide. El aviso se emitió a los 43 o 44 ms de mediana, 54 como máximo, y se pintó entre 51 y 65 ms de mediana, 74 como máximo.
- **Ritmo.** Atraso mediano de 3 ms. El máximo, al alinear, fue de 79 ms con 300 ms y de 171 con 1.5 s. La cola llegó a siete bloques. Todas las rutas que terminaron la frase acabaron al día.
- **Nivel.** Estable, la diferencia fue de 0.0 dB. Con las bajadas de 3 y 6 dB, el segundo más distinto se apartó unos −2 y −4 dB. El conjunto de la frase los promedia con la parte estable.
- La voz temprana respondía a los 0.4 s, cuando la alineación de 0.3 s ya había acabado. Si alguien habla antes, la 18A.4 mostró que tampoco se alinea.
- **Pausas del equipo.** En una de las primeras series, con otros programas trabajando, la función de audio tardó hasta 28 ms en una toma. En un ensayo aparte de las dos tomas tempranas, el equipo simulado llegó a llamarla con 66 ms de retraso. No se aisló la causa de ninguna de las dos. En las series siguientes no pasó de 1.2 ms. Con un equipo real, una pausa así puede perder audio. Se detecta y la toma se repite, o se anota si ya había una detección.

## Límites

- Un cambio de ganancia del micrófono puede fingir una voz. Aquí se mide el nivel, no se corrige.
- Una voz fuerte mientras se alinea impide escuchar esa frase.
- Dos tomas por escenario orientan el siguiente paso. No garantizan un porcentaje.
- Con teclado y voz, el teclado también pudo causar la detección.
- Ver los avisos en directo puede influir en cómo hablas. Por eso no dicen si son aciertos.

## Estado

Integrada en la PR 20. En la serie física, los dos detectores cumplieron el objetivo, 6/6 con voz y 0/4 falsos cortes, sin tomas descartadas. En las dos tempranas la persona reaccionó tarde, así que no se sabe qué ocurre si alguien habla durante la alineación. Se eligió el de 300 ms porque escucha unos 1.2 s antes. La [18B.1](PRACTICA18B1.md) lo usa para callar de verdad a Serena. Esta práctica sigue sin cortar y sirve de comparación.
