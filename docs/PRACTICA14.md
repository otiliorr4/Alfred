# Práctica 14 · ¿Me llamaste?

El objetivo es medir si Whisper Small reconoce «Alfred» como una llamada aislada sin confundirse con otro nombre o una mención dentro de una frase. Se usa el entorno de [voz](VOZ.md) con Small instalado. Desde la raíz del proyecto abre la práctica en PowerShell.

```powershell
.\.venv\Scripts\python.exe src\practica14.py
```

## Ocho tomas

La carga de Small es local y no enciende el micrófono. Para cada toma pulsa **F8** o **Grabar** y espera la indicación de la pantalla tras medio segundo de silencio. Di la frase una vez. El micrófono se cierra tras un segundo de pausa después de detectar actividad, o al llegar a seis segundos. Espera el resultado y pulsa **Continuar**, incluso si hubo un error de reconocimiento. **Esc** descarta la operación. **Descartar y repetir** sirve si te distraíste o leíste algo distinto.

| Toma | Indicación | Resultado esperado |
| --- | --- | --- |
| 1 | «Alfred» con voz normal | Detectada |
| 2 | «Alfredo» | Sin activación |
| 3 | «Alfred llegó temprano» sin pausa después del nombre | Sin activación |
| 4 | «¿Alfred?» con entonación de pregunta | Detectada |
| 5 | «¿Ya terminaste la tarea?» | Sin activación |
| 6 | «Alfred» un poco más lejos, si es posible | Detectada |
| 7 | Guardar silencio | Sin activación |
| 8 | Teclear ASDF varias veces al aparecer la indicación | Sin activación |

**Nombre detectado** es solo una señal visual. La prueba termina cada toma con el micrófono cerrado. No hay respuesta hablada, captura automática de una instrucción, envío al chat, herramientas ni cambios de permisos. Pulsa **Copiar resumen** al terminar y comunica cualquier circunstancia que pueda influir en el resultado, por ejemplo si no pudiste alejarte.

## Interpretación

El objetivo de esta serie es detectar las tres llamadas y evitar las cinco activaciones indebidas. Revisa también las categorías. Si en un control hablado aparece «sin actividad» o «voz dudosa», el detector permaneció inactivo pero esa toma aporta menos información sobre la distinción entre palabras.

**Escucha** es el tiempo de audio hasta el cierre. **Cálculo** mide el reconocimiento posterior al cierre. El resumen se limita a categorías de una lista fija, recuentos y tiempos. No incluye audio ni la transcripción. Se descartan entradas sin actividad, al límite de duración o con algún tramo de baja confianza.

Se prueba la transcripción completa sin glosario ni pistas del guion. Solo se admite el nombre aislado, ignorando mayúsculas y puntuación exterior habitual. Si Small transcribe «Alfredo» como «Alfred», la prueba lo cuenta como falsa activación. Una pausa larga después de «Alfred» puede separar la primera palabra del resto de una frase. La detección no identifica al hablante ni constituye autorización.

## Estado y límites

En una comprobación con Serena sintética, Small sin pistas reconoció el nombre aislado, rechazó «Alfredo» y descartó la mención. En una comparación previa, sugerir los dos nombres hizo que interpretase la llamada como «Alfredo». El dictado habitual conserva su glosario.

### Primera serie con voz real

Se detectaron las tres llamadas y no hubo activaciones en los cinco controles. La mediana del cálculo de Small para las tres llamadas fue de 1.67 s después de cerrar la entrada. No incluye la espera de un segundo de pausa ni mide la latencia de una sesión manos libres.

| Caso | Resultado observado |
| --- | --- |
| Llamada normal, pregunta y llamada a distancia | Tres detecciones. Cálculo de 1.69, 1.67 y 1.62 s, respectivamente |
| Nombre parecido | Small devolvió «Alfredo» y el indicador quedó apagado |
| Mención y conversación | Ambas se clasificaron como «otro texto». La mención no produjo una coincidencia con «Alfred» como palabra completa. El texto exacto no se conserva |
| Silencio | No se detectó actividad y se omitió Small |
| Teclado | Se alcanzó el límite de 6 s. La toma se descartó antes de transcribir |

El resultado de la mención no confirma que Small reconociera el nombre dentro de la frase. El control de teclado verifica el descarte por duración. No resuelve el falso corte durante la reproducción de la práctica 13, que usa otro detector.

Este ejercicio mide una primera referencia en tomas manuales. Para evaluar escucha manos libres habría que medir también falsas activaciones por tiempo de uso, consumo de recursos y tiempos de reacción con una sesión acotada y cancelable. No hay escucha permanente.
