# Práctica 18B.1 · Serena se calla cuando le hablas

Dices «Alfred, espera» mientras habla Serena y ella se calla. Si nadie habla, o solo se teclea, termina la frase. Es el **primer corte real** con el detector de 300 ms de la [18A.5](PRACTICA18A5.md).

Es una práctica aislada. Detecta que hay una voz, no de quién es ni qué dice. No transcribe, no ejecuta órdenes, no sigue escuchando tras el corte, no usa la red y no está conectada a la [práctica 17](PRACTICA17.md) ni al chat.

## Hacer la prueba

Con el [entorno de voz](VOZ.md), Serena y Silero instalados:

```powershell
.\.venv\Scripts\python.exe src\practica18b1.py
```

1. Elige el micrófono USB y las bocinas. Pon un volumen algo mayor de lo habitual y no lo cambies después.
2. Lee la consigna y pulsa F8. El micrófono se abre solo durante esa toma, once segundos como mucho.
3. Sigue la señal grande: **TECLEA** o **HABLA**. Si Serena se calla, la toma ha terminado.
4. Elige cómo sonó el final. El micrófono ya está cerrado. Después verás la consigna siguiente.
5. Con la última respuesta aparece el balance. Pulsa «Copiar resumen».

Esc, minimizar o cerrar cancelan la toma. Repite una solo si te distrajiste o falló el audio. **Que Serena no se calle también es un resultado.**

| Tomas | Qué haces |
| --- | --- |
| 1 y 2 | Silencio. Ajustan la resta del eco y fijan el umbral. Nunca cortan |
| 3 a 8 | Serena sola, voz normal, teclado, voz suave, Serena sola, y teclado con voz |
| 9 | Voz normal, con HABLA nada más empezar Serena |
| 10 | Voz normal, con HABLA a los 0.7 s de su voz |

## Cómo se calla

1. El detector trabaja en su hilo. Solo conoce los bloques captados y cuándo acaba la frase. No recibe el escenario ni las señales.
2. Su primera detección pide el corte una sola vez y despierta directamente al hilo de audio. La ventana se entera después y no interviene.
3. La función de audio entrega silencio en cuanto ve la petición. El hilo de audio **cierra el flujo sin esperar a otra llamada**, y con él el micrófono.
4. Lo que faltaba de la frase no se guarda ni se reproduce. La toma siguiente empieza en silencio y con su propia frase.

**Por qué se cierra el flujo.** El equipo tiene en cola voz ya entregada. Según el código de PortAudio 19.7, abortar desde la función de audio no la descarta en MME ni en DirectSound: seguiría sonando. Al cerrar se detiene la salida en los dos, y también en WASAPI.

**El precio es un posible chasquido.** La cola se corta en una muestra cualquiera, sin suavizar. Bajar el volumen poco a poco obligaría a dejar sonar la cola. En la simulación, eso serían unos 95 ms más de voz con una cola de 80. Se eligió callar antes, y por eso la ventana pregunta si oíste un chasquido o restos de voz.

## Qué cuenta

| Resultado | Significado |
| --- | --- |
| Corte útil | Detección tras HABLA, y Serena se calló con voz pendiente |
| Falso corte | Detección en un control, antes de HABLA o durante el teclado previo |
| Ambiguo | Detección en el límite de HABLA |
| Detección tardía | Ya se había entregado toda la voz. No había nada que cortar |
| Omisión | Hubo que hablar y Serena terminó |
| Sin corte | Un control que terminó la frase |
| No evaluable | Sin alineación o con el detector averiado. Serena termina y la toma no se repite |

- Un falso corte puede llegar antes de que aparezca HABLA. Esa señal ya no se exige.
- Cancelar nunca es un corte, tampoco si Esc coincide con la detección.
- Si el audio falla sin que haya detección, la toma se descarta y se repite. Si ya la había, se conserva como **corte con un fallo**. El resumen lo cuenta aparte de los cortes útiles y no sirve para cumplir el objetivo.
- El objetivo exploratorio es **3/3 cortes útiles con voz y 0/3 falsos** en las seis tomas principales, sin fallos. Las dos tempranas van aparte.

**Lo que oíste** va en su propia línea. No cambia el resultado. Si contradice lo registrado, el resumen lo señala. Hasta que respondes la última toma, el balance no se ve ni se copia. Si esa toma acaba con un cierre sin confirmar, ya no se puede responder y el resumen sale completo.

### Tiempos

| Medida | Cómo se mide |
| --- | --- |
| Del final del sonido que decide a pedir el corte | Muestras de audio, más la espera y el cálculo con el reloj del equipo |
| De pedirlo a no entregar más voz | Reloj |
| De pedirlo a confirmar el cierre | Reloj |
| Cola de salida | Lo que anuncia el controlador, sin medir. Se descarta |

**Ninguno mide cuándo se callan las bocinas.** El tiempo desde HABLA incluye además tu reacción.

## Audio y privacidad

- El micrófono está cerrado al empezar, entre tomas y mientras respondes.
- Los equipos se buscan por nombre antes de cada toma. Si falta el USB, avisa y no abre otro.
- Si el sistema no confirma el cierre, también al cancelar, aparece **«cierre sin confirmar»**. No se abre otra toma: copia el resumen, cierra la práctica y vuelve a abrirla.
- El audio de una toma se borra al cortar, terminar, cancelar o fallar. No se guarda en disco.
- El resumen no contiene audio, nombres de equipos, rutas ni textos.

## Resultados simulados

Series en tiempo real, con la ventana, Serena y Silero reales. El equipo, su cola de salida, la sala y la persona eran simulados. La persona respondía 0.4 s después de cada señal.

| Serie | Con voz | Falsos cortes |
| --- | --- | --- |
| Nivel estable, 3 series, a 48 y 44.1 kHz | 9/9 | 0/9 |
| Tomas tempranas de esas series | 6/6 | |
| Ganancia −6 dB a mitad de la frase, 48 kHz | 3/3 cortadas | **2/3**, las dos de Serena sola |

- El corte se pidió entre 43 y 46 ms de mediana después del sonido que decide, 49 como máximo. De ahí al cierre pasaron entre 16 y 20 ms de mediana, 21 como máximo. En la simulación, casi todo era la espera del bloque en curso.
- Sin corte, la frase se entregó intacta. Con corte, se entregó su principio exacto y después silencio.
- Con la ventana atascada 150 ms en cada vuelta, el corte no se retrasó.
- El salto al callar llegó a superar en 5 dB la voz de ese momento. Podría oírse, aunque en la serie física no se percibió.

## Resultado físico

Una serie con micrófono USB y bocinas, con las diez tomas válidas. Se repitió la primera toma de Serena sola, que también había terminado sin corte, y se canceló otra.

| Tomas | Registrado | Oído |
| --- | --- | --- |
| Voz normal, voz suave, y teclado con voz | 3/3 cortes útiles | Limpios |
| Serena sola, dos veces, y teclado | 0/3 falsos cortes | Terminó la frase |
| Las dos tempranas, aparte del objetivo | 2/2 cortes | Limpios |

**Cumple el objetivo exploratorio.** Los cinco cortes se percibieron inmediatos, sin chasquido ni restos de voz. Por eso se mantiene el cierre inmediato, sin suavizar.

- La serie no permite saber qué ocurre si alguien habla durante los primeros 0.3 s de Serena.
- En la toma con teclado y voz no se puede saber cuál de los dos causó el corte.
- La serie no puso a prueba un cambio de ganancia. El riesgo de un falso corte sigue ahí.

## Límites

- Un cambio de ganancia del micrófono puede callar a Serena sin que nadie hable. Aquí se documenta, no se corrige.
- Una voz fuerte durante los primeros 0.3 s de Serena puede impedir la alineación. Entonces termina la frase.
- Otra voz, una televisión o alguien cerca también pueden callarla.
- Con teclado y voz, el teclado también pudo causar el corte.
- Una toma por escenario, dos con Serena sola, orienta el siguiente paso. No garantiza un porcentaje.

## Estado

Probada con dobles, en simulación y en una serie física de diez tomas, que cumplió el objetivo. Integrada en la PR 21. Sigue aislada de la conversación. La [18B.2](PRACTICA18B2.md) mide si se puede conservar la frase que interrumpe.
