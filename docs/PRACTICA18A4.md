# Práctica 18A.4 · ¿Puede decidir mientras llega el audio?

La [18A.3](PRACTICA18A3.md) detectó la voz con la toma completa ya grabada. Aquí el mismo método recibe el audio en bloques de 20 ms, como llegaría en vivo. ¿Decide lo mismo? ¿Cuánto tarda? ¿Le da tiempo al equipo?

**Es una simulación.** No abre el micrófono ni las bocinas, no usa la red, no guarda audio y no detiene a Serena. No está conectada a la [práctica 17](PRACTICA17.md). La [18A.5](PRACTICA18A5.md) lleva el detector al micrófono, sin cortar.

## Ejecutarla

Con el [entorno de voz](VOZ.md), Serena y Silero instalados:

```powershell
.\.venv\Scripts\python.exe src\practica18a4.py --parte comparar
```

| Opción | Valores |
| --- | --- |
| `--parte` | `comparar`, los cinco escenarios de la 18A.3. `tempranas`, hablar o teclear al principio de la frase. `fallos`, ganancia y señal perdida. `ritmo`, un bloque cada 20 ms de reloj. `todo`, por defecto, tarda varios minutos |
| `--semilla` | Cambia la sala, los ruidos y los retardos |
| `--frecuencia` | 48000 o 44100 |
| `--deriva` | Diferencia entre los relojes de entrada y salida, en ppm |

Serena y Silero son los reales. La sala, el ruido y el teclado son sintéticos. La persona es la voz de Serena a otro tono, porque no hay otra voz instalada.

## Qué se compara

Los cuatro recorridos usan la misma toma, calibración y referencia.

| Recorrido | Alineación | Empieza a escuchar |
| --- | --- | --- |
| Toma completa, la 18A.3 | 1.5 s | Tras alinear |
| Por bloques | 1.5 s | Igual |
| Por bloques, mismo tramo | 0.3 s | Igual que con 1.5 s |
| Por bloques, desde el inicio | 0.3 s | En cuanto alinea |

El umbral, 6/8, las dos ventanas de Silero y la resta congelada son los de la 18A.3. No se ajustó nada con el piloto ni con estos resultados.

## Cómo funciona

- El detector recibe cada bloque captado y el que se entregó a la salida en ese momento. No conoce el escenario, cuándo habla la persona ni lo que falta por llegar del micrófono. Sí sabe cuándo acaba la frase, porque Alfred la reproduce.
- El remuestreo, el filtro, la resta y Silero conservan su memoria de un bloque a otro. Nada se calcula dos veces y la memoria no crece.
- El filtro de graves necesita 20 ms posteriores a cada muestra. El detector los espera. Con el remuestreo y el tamaño del bloque, una decisión sale entre 20 y 40 ms después de la señal que la causa.
- El desfase se estima una vez, con el prefijo, y no cambia.
- Cada bloque debe traer exactamente 20 ms de micrófono y de salida, con valores finitos. Uno irregular termina la toma sin avanzar el reloj. No se rellena, porque desplazaría el eco.
- **Una decisión emitida no se retira.** Si después se pierde la captura, sigue contando y el informe añade el fallo.

### Qué cuenta como toma medida

| Parte de la toma | Uso |
| --- | --- |
| Desde que empieza a escuchar hasta el final de la frase | Se evalúa |
| Unos 20 a 60 ms más | Solo completan el filtro y el bloque. Si faltan, la captura está incompleta |
| Resto de la cola | No se usa. Si se pierde la señal ahí, no invalida la toma, igual que en la 18A.3 |

Sin decisión, una toma solo cuenta como control correcto u omisión si el detector **terminó** ese tramo con al menos ocho tramas evaluadas. En cualquier otro caso es no evaluable. Los costes solo incluyen tomas terminadas. `ritmo` se detiene si el detector falla, lo anuncia como **medición no válida** y sale con error.

| Estado | Significado |
| --- | --- |
| Sin escuchar todavía | Serena no ha empezado o aún se está alineando |
| Escuchando | Evalúa cada trama |
| Terminado | Evaluó la frase completa. Sin decisión, es silencio u omisión |
| Sin alineación | No reconoció a Serena. No escucha en esa frase |
| Captura perdida | Muestras congeladas con la regla de la 18A.3, o saturación |
| Bloque no válido | Otro tamaño, otro tipo de dato o valores no finitos, en el micrófono o en la salida |
| Silero no respondió | Falló o no dio una única puntuación real de 0 a 1 con una memoria compatible |
| Tramo insuficiente | La frase acabó sin ocho tramas que evaluar |
| Captura incompleta | El banco se quedó sin bloques antes del final |

## Resultados simulados

Cuatro series con salas distintas, a 44.1 y 48 kHz, con derivas de −150, 0, 30 y 150 ppm y retardos de 95 a 165 ms.

| Recorrido | Con voz | Falsos cortes | Mismo resultado e instante que la 18A.3 |
| --- | ---: | ---: | ---: |
| Toma completa | 36/36 | 0/24 | |
| Por bloques, 1.5 s | 36/36 | 0/24 | 60/60 |
| Por bloques, 0.3 s, mismo tramo | 36/36 | 0/24 | 60/60 |
| Por bloques, 0.3 s, desde el inicio | 36/36 | 0/24 | 48/60, de −60 a +20 ms |

**Por qué difiere el último.** La alineación no es la causa, porque en el mismo tramo coincide. Al empezar 1.2 s antes, las ventanas de Silero de 32 ms quedan media ventana desplazadas. Al cuadrarlas en dos de las series, desaparecieron los adelantos de 20 y 60 ms.

### Hablar al principio de la frase

Seis tomas por caso, en dos series.

| Caso | Por bloques, 1.5 s | Por bloques, 0.3 s, desde el inicio |
| --- | --- | --- |
| Voz normal a 0.1 o 0.3 s | 0/12, sin alineación | **0/12, sin alineación** |
| Voz normal de 0.5 a 1 s | 0/18, sin alineación | 18/18 |
| Voz suave a 0.1 s | 0/6 | 5/6, una sin alineación |
| Voz suave de 0.3 a 0.7 s | 0/18 | 18/18 |
| Voz suave a 1 s | 2/6 | 6/6 |
| Cualquiera a 1.5 o 1.8 s | 24/24 | 24/24 |
| Teclado desde 0.1 s | 0/6 falsos, tres sin alineación | 0/6 falsos, cuatro sin alineación |
| Teclado desde 0.7 s | 0/6 falsos | 0/6 falsos |

Con 1.5 s, el detector por bloques coincidió con la toma completa en las 96. Con 0.3 s **no se decide a los 300 ms**. Hay que sumar el retardo del equipo, la separación de 50 ms, ocho tramas y el filtro. En la simulación empieza a escuchar a unos 480 ms de la voz de Serena y no puede avisar antes de unos 660 ms. Con 1.5 s son unos 1680 y 1860 ms.

Una voz normal que coincide con la alineación la impide, y el detector no escucha el resto de esa frase.

### Tiempos

| Medida | Resultado |
| --- | --- |
| Del inicio de la voz a poder avisar, en los cinco escenarios | Mediana de 140 a 160 ms, máximo 180 ms. De ellos, 20 a 40 son la espera de muestras |
| Lo mismo, si la voz empieza durante la alineación de 0.3 s | Hasta 660 ms |
| Cálculo por bloque, en tomas terminadas | Mediana de 0.6 a 1.5 ms, p95 de 1.5 a 4.5 ms, con varias simulaciones a la vez |
| Bloque más lento, el que alinea | Con 1.5 s, unos 75 ms y hasta 382 con el equipo cargado. Con 0.3 s, unos 30 ms y hasta 185 |
| Atraso a ritmo real, mediana/p95/máximo | 1.6/2.5/78 ms con 1.5 s. 1.6/2.5/35 ms con 0.3 s |
| Cola máxima a ritmo real | 2 bloques con 1.5 s. Ninguno con 0.3 s |
| Atraso en el último segundo evaluado | Menos de 3 ms. No crece |
| Trabajo hecho en esa prueba | 441 bloques y el tramo completo: 301 tramas con 1.5 s y 361 con 0.3 s. Los dos decidieron |
| Memoria que conserva el detector | 711 KiB con 1.5 s, 411 KiB con 0.3 s. Al alinear, un pico de 59 y 29 MiB. No incluye Silero |

El ritmo real se midió con dos hilos y sin equipos de audio. El cálculo por bloque y la cola de las demás partes salen de costes medidos, no de una captura en vivo. La demora empieza con el sonido, sin la reacción de la persona, así que no se compara con los tiempos desde HABLA de la 18A.3.

### Cambios y pérdidas de señal

Nadie habla, salvo en la última fila. Seis tomas por caso. Los cuatro recorridos dieron lo mismo, menos en esa fila.

| Caso | Resultado |
| --- | --- |
| Nivel estable | 0/6 falsos cortes |
| **Ganancia −3 dB a mitad de la frase** | **5/6 falsos cortes** |
| **Ganancia −6 dB** | **6/6 falsos cortes** |
| Ceros durante 300 ms o hasta el final | 12/12 no evaluables, sin decisión |
| Voz y, dos segundos después, ceros | Por bloques, 6/6 aciertos con captura perdida después. La toma completa las descarta |

La última fila es la única diferencia con la 18A.3 al alinear con 1.5 s. En vivo la decisión ya habría salido antes de la pérdida.

## Límites

- **Un cambio de ganancia del micrófono finge una voz**, también por bloques. Procesar antes no lo resuelve y aquí no se intenta corregir.
- Si alguien habla fuerte en los primeros 300 ms, esa frase queda sin detección.
- Salas y voces simuladas. La persona comparte motor de voz con Serena y habla bastante más alto que su eco. No predice el resultado en un escritorio.
- No mide la espera de los controladores de audio, otros programas ni el equipo con batería. El ritmo real se probó con una frase.
- Detecta actividad de voz, no quién habla.

## Estado

Integrada en la PR 19. Probada con dobles y medida en simulación con Serena y Silero locales. No abre el micrófono. La [18A.5](PRACTICA18A5.md) observa el mismo detector en vivo sin cortar, con 1.5 s como referencia y 0.3 s en paralelo.
