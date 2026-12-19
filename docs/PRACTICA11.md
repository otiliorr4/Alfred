# Práctica 11 · ¿Cuánto tarda en responder?

Queremos saber cuánto esperas desde que terminas de hablar hasta que empieza la voz de Serena. La prueba aísla el audio local en la laptop. Usa Small, el glosario de fábrica y dos respuestas predefinidas. No consulta el chat, no ejecuta herramientas y no requiere clave de API.

## Cinco tomas

Con el entorno de [voz](VOZ.md) y los modelos locales Small y Serena preparados, ejecuta desde la raíz en PowerShell lo siguiente.

```powershell
.\.venv\Scripts\python.exe src\practica11.py
```

1. Ajusta el volumen para escuchar a Serena y mantén la misma salida de audio. Para comparar con las prácticas anteriores, usa la laptop conectada a la corriente.
2. Pulsa **F8**, espera **Habla ahora** y pregunta **«Alfred, ¿estás ahí?»** con tu voz normal. Deja que Serena termine.
3. Elige **Fluida**, **Aceptable** o **Lenta** según la espera hasta oír la primera palabra. La duración de la respuesta es otra cosa. Si la transcripción tiene errores pero oíste a Serena, conserva la toma.
4. Repite hasta completar cinco tomas sin cerrar la ventana. **Esc** cancela la operación. **Descartar y repetir** mantiene la posición en la serie. Si descartas la primera lectura tras cargar Serena, el motor seguirá cargado. Para volver a medir el arranque, cierra y abre la práctica.
5. Pulsa **Copiar resumen** y pega los resultados. Indica si usaste bocinas o audífonos y si escuchaste algún corte. Si la entrada o la salida falla, revisa el dispositivo en Windows y vuelve a intentar. El inicio del flujo de salida no garantiza que el audio sea audible.

## Interpretación

La primera respuesta es breve y normalmente incluye la carga inicial de Serena. Las siguientes son larga, breve, larga y breve. El orden alterno permite comparar dos muestras por longitud con el motor cargado. La pregunta se repite para variar lo menos posible el tiempo de transcripción.

| Medida | Intervalo |
| --- | --- |
| Cierre | Desde la última trama marcada como voz por el detector hasta disponer del recorte. Incluye la pausa de un segundo y el cierre de entrada |
| Small | Reconocimiento local del recorte con el modelo ya cargado |
| Carga | Inicialización de Serena si hace falta |
| Síntesis | Preparación de la respuesta y generación del audio normalizado, excluida la carga |
| Salida | Preparación del dispositivo y arranque del flujo de reproducción |
| Espera | Desde la última actividad observada hasta el arranque del flujo. Las cinco medidas suman esta espera salvo redondeo |

La medición usa un reloj monotónico en el trabajador. El tamaño de los bloques del micrófono, el ruido y los búferes de salida, sobre todo por Bluetooth, pueden separar la estimación de lo que percibes. El tiempo de hablar, la carga previa de Small, la revisión de un borrador, la generación de texto por un proveedor y la duración de la reproducción quedan fuera.

Las medianas separan respuestas breves y largas y excluyen el primer uso del motor y las tomas que llegan al límite de seis segundos. Una toma sin voz o texto claro no inicia la síntesis. Cada intento requiere F8 o pulsar Grabar. Esc impide continuar hacia la reproducción, aunque una carga de modelo en curso puede tardar en regresar.

Solo se sintetizan las dos frases del guion. El audio y el texto permanecen en memoria durante la prueba y no se escriben en archivos. El resumen se copia a petición y contiene métricas y valoraciones, sin transcripciones.

## Primera medición con voz real

Se completaron las cinco tomas con voz humana y salida física. Los tiempos están en segundos. Se usan las medianas del resumen para la espera y se calculan las demás columnas a partir de los valores redondeados de cada toma.

| Condición | Tomas | Cierre | Small | Carga | Síntesis | Salida | Espera | Valoración |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Breve al arrancar | 1 | 1.04 | 1.80 | 1.53 | 1.21 | 0.04 | 5.62 | Aceptable |
| Breve con Serena cargada | 2 | 1.06 | 1.73 | 0 | 0.74 | 0.02 | 3.55 | Fluida en ambas |
| Larga con Serena cargada | 2 | 1.05 | 1.89 | 0 | 1.79 | 0.03 | 4.75 | Aceptable en ambas |

Small fue la etapa más larga en las respuestas breves. Entre respuestas breves y largas con el motor cargado, unos 1.06 s de los 1.20 s adicionales correspondieron a la síntesis. La carga inicial de 1.53 s solo apareció una vez. El primer intento también tuvo una síntesis más lenta que los demás intentos breves.

Con dos muestras por longitud y textos fijos, los resultados orientan el siguiente experimento. No establecen un umbral general de fluidez ni predicen la latencia del chat. La salida mide el arranque del flujo y excluye el retardo acústico.

### Comparación propuesta

Conservar Small, el segundo de pausa y la misma respuesta completa. Comparar sintetizarla entera con reproducir una primera oración informativa mientras se prepara el resto. Alternar el orden de las variantes con Serena ya cargada. Medir la espera inicial, el hueco entre oraciones y la duración total. Valorar continuidad y comprobar Esc durante la segunda síntesis. Esta variante sigue pendiente.
