# Práctica 18A.2 · ¿Cuánto eco de Serena podemos reducir?

Cuando Serena habla por las bocinas, su voz vuelve al micrófono. Alfred conoce exactamente lo que reproduce, así que puede calcular cómo llega y restarlo. Aquí medimos cuánto se reduce y si la resta sigue funcionando al volver a abrir el audio y con una frase nueva.

Todo es local. Sin chat, red, transcripción, teclado ni acciones. Nada interrumpe a Serena y no está conectada a la [práctica 17](PRACTICA17.md).

## Prueba de un minuto

Desde la raíz, con el [entorno de voz](VOZ.md) y Serena instalada:

```powershell
.\.venv\Scripts\python.exe src\practica18a2.py
```

1. Comprueba **Micrófono** y **Bocinas**. Usa bocinas, no auriculares.
2. Pon en Windows un volumen algo mayor de lo habitual, sin que moleste. Después no lo cambies, ni muevas el micrófono o las bocinas.
3. Pulsa **F8** en cada una de las tres tomas y guarda silencio, sin teclear, hasta que ponga **MICRÓFONO CERRADO**.
4. Pulsa **Copiar resumen**.

| Toma | Qué suena | Para qué sirve |
| --- | --- | --- |
| 1 | Frase A | Ajusta la resta. No cuenta como prueba |
| 2 | La misma frase A | Comprueba el ajuste al volver a abrir el audio |
| 3 | Frase B, distinta | Comprueba el ajuste con contenido nuevo |

Cada toma dura unos ocho segundos. **Repetir última** es para distracciones y queda contado. Si cambia el volumen, la posición o un equipo, usa **Reiniciar serie**. **Esc**, minimizar o cerrar cancelan la toma y la descartan.

Si Serena casi no llega al micrófono o este se satura, la toma no se acepta y el motivo queda en el resumen. En la primera toma basta con cambiar el volumen y repetir.

## Cómo leer el resumen

- **Fondo, original, fija y realineada** son niveles en dBFS por encima de 150 Hz. Más negativo es más silencioso.
- **Reducción** es `10 log10(energía original / energía residual)`. Tres dB quitan la mitad de la energía y diez, el 90 %. Un valor negativo significa que la resta empeoró la señal.
- **Fija** aplica el ajuste de la primera toma tal cual. **Realineada** corrige antes el desfase de esa toma. Se juzga siempre la realineada. Se decidió antes de medir, no porque salga mejor. El resumen indica en cada toma si realinear **ayuda**, **perjudica** o **apenas cambia**, con el límite en 3 dB. Si falta evidencia, no lo valora.
- **Sobre el fondo** es una referencia aproximada de cuánto se podría reducir. El fondo es la mediana del silencio inicial. Si el ruido cambia durante la frase, deja de ser comparable.
- **Desfase** es cuánto cambió el retardo respecto a la calibración, al principio y al final. Si ambos coinciden, el cambio ocurrió al abrir el audio. Si difieren, cambió durante la toma y la causa no se conoce.
- **Nivel del eco** es cuánto cambió respecto a la calibración. No se corrige y limita la resta. El dato no dice la causa: puede ser el volumen, la posición o una ganancia automática del micrófono.
- **Silero** es la parte del tramo que parece voz antes y después de restar. Es un dato secundario y puede faltar. Un 0 % no significa silencio.

| Resultado de una toma | Condición |
| --- | --- |
| Evidencia insuficiente | Serena supera el fondo en menos de 6 dB o el desfase es indeterminado |
| Mejora | Reducción de 3 dB o más |
| Empeora | Reducción de −1 dB o menos |
| Sin cambio claro | El resto |

La conclusión solo habla de **mejora repetida** si mejoran la segunda y la tercera toma. Los límites se fijaron antes de la prueba física.

## Cómo se mide

1. La entrada y la salida comparten un flujo. La trama n del micrófono corresponde a la trama n entregada a las bocinas. La referencia es lo entregado, ya convertido de frecuencia, con su volumen y su recorte.
2. Cada toma añade 0.6 s de silencio antes de la frase, para medir el fondo, y 0.8 s después, para captar la cola.
3. **Calibración.** Se busca cuándo llega el sonido directo y se ajusta por mínimos cuadrados una respuesta de 100 ms a 16 kHz. Los relojes del micrófono y las bocinas pueden ir a ritmos distintos, así que también se estima esa diferencia, en partes por millón. Solo se corrige si explica al menos un 1 % del residuo. Todo queda congelado.
4. **Evaluación.** Los primeros 1.5 s con voz solo sirven para estimar el desfase, hasta ±400 ms y con fracciones de muestra. Tras 50 ms de separación, el resto se puntúa con las mismas muestras para los tres niveles. El eco esperado se prolonga con silencio y nunca da la vuelta.
5. El desfase es **indeterminado** si el parecido es menor de 0.5 o si otro retardo, a más de 2 ms, llega al 90 % del mejor.
6. El desfase final se calcula después, con los últimos 1.5 s, y no cambia ninguna cifra.

**Por qué corregir el ritmo.** En la simulación, con 30 ppm de diferencia la reducción baja de 18 a 8 dB si no se corrige, y con 100 ppm, a 2 dB. Sin esa corrección, un mal resultado no permitiría distinguir un eco imposible de restar de dos relojes distintos. Si el ritmo cambia después de la calibración, el desfase final lo muestra.

## Audio y privacidad

- El micrófono se abre solo en cada toma iniciada y se cierra al terminar, antes del análisis. No se envía a las bocinas.
- A diferencia de la [18A](PRACTICA18A.md), el sonido queda en la memoria del equipo desde que empieza la toma hasta que termina el análisis, se cancela o falla. Son unos nueve segundos en total, de los que el análisis ocupa cerca de uno.
- Al terminar se sobrescriben con ceros la grabación, su copia a 16 kHz y la que recibe Silero, también si este falla. Las señales intermedias de los cálculos y las copias internas de las bibliotecas solo se liberan. Python no garantiza cuándo desaparecen de la memoria.
- Entre tomas solo quedan la respuesta estimada de la sala, el retardo, el ritmo y las métricas. Nada se escribe en disco.
- El resumen no contiene audio, nombres de equipos ni rutas.

## Límites

- Solo mide a Serena con la persona en silencio. No demuestra que se conserve otra voz, que desaparezca el teclado ni que funcione en vivo.
- La resta es lineal. Unas bocinas que distorsionan, o un micrófono con reducción de ruido, cancelación de eco o ganancia automática, la limitan.
- Estimar el desfase usa 1.5 s de la voz de Serena. Una conversación real no podría esperar tanto sin protección.
- Un ruido durante el tramo evaluado reduce la mejora medida. El resumen no puede saber si lo hubo.
- Tres tomas en una habitación no demuestran que funcione en otras condiciones.

## Estado

Probada con un flujo y una sala simulados a 44.1 y 48 kHz, y con una serie física con micrófono USB y bocinas.

**Mejora repetida.** La resta realineada redujo el eco unos 15 dB con la misma frase y con otra nueva, cerca del 97 % de su energía por encima de 150 Hz. Las ventanas que Silero toma por voz pasaron a 0 % en ambas.

- **Realinear fue imprescindible.** El retardo cambió varios milisegundos al volver a abrir el audio. Con la resta fija el eco aumentó unos 4 dB en las dos tomas.
- Dentro de cada toma no se apreció ningún cambio de retardo. No demuestra que los relojes sean idénticos.
- El residuo no es silencio. Con la frase nueva quedó unos 6 dB por encima del fondo inicial.
- Hubo una toma cancelada, de motivo desconocido, y ninguna repetida ni fallida.
- Es una sola sesión, con la persona en silencio. No dice nada todavía sobre otra voz, el teclado ni los cortes en vivo.

La serie se hizo antes de precisar los textos del resumen y el borrado del búfer de Silero. El método, las cifras y la conclusión no cambian.
