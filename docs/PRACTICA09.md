# Práctica 09 · ¿Reconoce MATLAB sin inventarlo?

La práctica 08 mostró menos errores con Small a cambio de mayor espera. Esta prueba mide si unas pistas de vocabulario ayudan y si podemos reducir la espera con una búsqueda más sencilla. La [conversación](VOZ.md) adopta el ajuste Glosario. La práctica usa siempre la lista original para poder repetir la comparación.

## Primera serie con voz real

| Ajuste | Errores en 48 palabras | Frases exactas | Términos | Medianas técnica / cotidiana |
| --- | --- | --- | --- | --- |
| Normal | 9 | 6/10 | 2/7 | 1.82 / 1.77 s |
| Glosario | 1 | 9/10 | 7/7 | 1.82 / 1.76 s |
| Rápido | 4 | 8/10 | 6/7 | 1.77 / 1.74 s |

Los tres conservaron la negación en la segunda frase cotidiana, con una sustitución de verbo. Ninguno añadió términos del glosario en el bloque cotidiano. El detector filtró ambas tomas sin voz antes de la inferencia. El resultado solo caracteriza estas tomas.

## Cómo probar

1. Abre **Alfred - Practica 09** en el equipo preparado. Cierra otras ventanas de Alfred para liberar memoria. Habla a la distancia habitual y con tu pronunciación normal, especialmente en las siglas.
2. En los primeros dos bloques pulsa **F8** por cada frase. Espera 1.5 s en silencio hasta «Habla ahora» y lee una vez en los 4.5 s restantes. Usa **Repetir anterior** si te interrumpen o si te equivocas al leer. Esc cancela la operación. La inferencia en curso puede tardar en regresar.
3. Pulsa **Comparar** tras cada bloque y revisa el texto desplazándote hacia abajo. Después pulsa **Siguiente bloque**. Conserva también los errores del modelo. Repetir hasta acertar sesgaría la medición.
4. El tercer bloque se hace **sin hablar**. Pulsa F8 y guarda silencio seis segundos. Pulsa F8 otra vez, espera «Teclea ahora» y teclea unas letras sin leerlas en voz alta. Pulsa **Comparar**.
5. Pulsa **Copiar resumen** al final. Acumula los tres bloques y solo copia métricas. Antes de cerrar, anota aparte si algún ajuste confundió MATLAB, Alfredo o la negación de «No abras…». No hace falta enviar grabaciones.

Las frases son material de prueba. La ventana no abre programas, no usa la API y no guarda audio en disco. Libera los recortes al terminar cada comparación y conserva las transcripciones en memoria hasta cerrar. Si se cancela una comparación, las tomas siguen disponibles para reintentarla.

## Ejecución desde el repositorio

Con Python 3.13, Tk y el entorno de [voz](VOZ.md), reutiliza Small verificado de la [práctica 08](PRACTICA08.md). Si falta, consulta allí la instalación con descarga explícita. El inicio normal no descarga modelos.

~~~powershell
.\.venv\Scripts\python.exe src\practica09.py
~~~

## Interpretación

| Ajuste | Vocabulario sugerido | Ancho de búsqueda |
| --- | --- | --- |
| Normal | Ninguno | 3 |
| Glosario | Alfred, MATLAB, Simulink, Arduino, ESP32, STM32 | 3 |
| Rápido | El mismo glosario | 1 |

Small trabaja en español en CPU int8 con cuatro hilos. Los tres ajustes reciben exactamente el mismo recorte. El orden rota por toma. El glosario es fijo, independiente de la frase esperada. Compara Normal con Glosario para aislar las pistas y Glosario con Rápido para aislar la búsqueda. El nombre Rápido indica una hipótesis.

- **WER, exactas y errores por frase** siguen la [práctica 08](PRACTICA08.md). Aquí también se cuentan palabras de otros alfabetos y se agrupan ESP 32 y STM-32 como ESP32 y STM32. Otras grafías pueden penalizar una transcripción comprensible. La mediana excluye captura y carga del modelo.
- **Términos** cuenta las coincidencias de vocabulario por frase, incluido Alfred. **Términos extra** cuenta los términos distintos sugeridos que aparecen fuera de lugar en cada frase. Revisa si «Alfredo» cambió a «Alfred».
- **Sin voz** se evalúa aparte. «Filtrada» indica que el detector descartó la toma antes de Small. «Sin texto» indica que el reconocedor no devolvió texto útil. «Texto» es un falso positivo. Una entrada completamente nula exige revisar el micrófono. Dos tomas filtradas solo validan el detector en esas condiciones.

Prioriza conservar el sentido, las negaciones y los nombres. Revisa los falsos positivos y el dictado cotidiano. Confirma el resultado con frases nuevas en la ventana integrada. Esta muestra corta no mide la frecuencia de fallos en uso diario.
