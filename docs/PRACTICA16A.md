# Práctica 16A · Primera conversación local

Una pulsación de F8 permite llamar a Alfred y hacerle una pregunta. Usa el [entorno de voz](VOZ.md) con Small y Serena instalados. La práctica no necesita conexión, clave de API ni cambios en la ventana habitual. Desde la raíz del repositorio ejecuta en PowerShell

```powershell
.\.venv\Scripts\python.exe src\practica16a.py
```

## Tres intentos

Comprueba que puedas oír las bocinas. Espera **Listo para empezar**. Al cargar se prepara el saludo en memoria con Serena sin activar los dispositivos. En cada fila pulsa **F8** una vez o usa **Iniciar**. Guarda silencio al principio y espera **Di el nombre ahora**.

| Intento | Di el nombre | Al ver «Pregunta ahora» | Qué comprobar |
| --- | --- | --- | --- |
| 1 | Alfred | ¿Qué hora es? | Serena saluda y dice la hora del equipo. |
| 2 | Alfredo | Guarda silencio | El intento debe terminar sin saludo ni segunda escucha. |
| 3 | Alfred | Dime la fecha. | Serena saluda y dice el día de la semana, número y mes. |

Pronuncia el nombre aislado. Si Alfred lo reconoce, oirás «¿Sí, señor?». Espera a que termine y aparezca la señal para preguntar, sin pulsar otra tecla. Una vez que aparece **Fin del intento**, lee la siguiente indicación. Si la pantalla pide repetir por un fallo de captura, vuelve a pulsar F8 para ese intento. Al completar los tres, pulsa **Copiar resumen** antes de cerrar.

**Esc** con la ventana enfocada, minimizar o cerrar cancela todo el intento. Si se cancela durante el saludo, el micrófono no debe volver a abrirse para la pregunta. Si el controlador no confirma el cierre, se bloquea el reinicio. Cierra la ventana y revisa el indicador de Windows.

## Interpretación

- El resumen conserva las categorías y las esperas de hasta 20 intentos en esta ventana. Solo se copia al pulsar el botón. La frase reconocida, la hora y la fecha no aparecen en el resumen.
- Cada espera empieza al recibir la última trama activa y termina al arrancar el flujo de salida de Serena. Incluye el segundo de pausa, Small y la preparación de audio que corresponda. No mide cuándo se oyó por las bocinas. Comprueba personalmente si el saludo sonó natural, si pudiste preguntar a tiempo y si la respuesta fue correcta.
- «Alfredo» en la segunda fila indica que se reconoció el nombre parecido. «Sin actividad» o «voz dudosa» tampoco activan el saludo, pero no demuestran que Small distinguiera los dos nombres.
- «Fuera de alcance» indica una frase distinta de las admitidas. Se explica el alcance en voz alta sin repetir la petición. «Cancela» durante la pregunta termina sin respuesta cuando se reconoce. Usa Esc para detener la reproducción.

## Alcance y privacidad

Una entrada dura como máximo ocho segundos de captura. La primera mide el fondo durante un segundo. Solo una llamada aislada aceptada permite reproducir el saludo. La captura queda cerrada durante la salida. Tras el saludo se esperan 250 ms y se abre una segunda entrada con el umbral del mismo intento. Evita hablar durante el saludo. No se puede interrumpir a Serena con la voz.

Small analiza el recorte completo sin pistas. No se aceptan finales incompletos. La segunda frase se compara con una lista cerrada. La única herramienta disponible es `obtener_fecha_hora`, sin argumentos, a través de `tools.execute`. La respuesta se construye a partir de la evidencia del reloj de Windows. No hay chat, memoria persistente, apertura de programas ni escucha permanente. Nadie obtiene permisos por pronunciar un nombre.

## Verificación

Se reprodujo la serie con Tk oculto, los dos motores locales, voz sintética y entrada y salida simuladas a 44.1 kHz. Se abrieron cinco entradas y cuatro salidas sin solapamiento. La hora y la fecha siguieron las rutas esperadas y «Alfredo» terminó en silencio. En ensayos separados Small confundió «¿Qué día es hoy?» con «¿Qué día soy?». Se mantuvo el rechazo de frases ambiguas y se eligió «Dime la fecha» para la guía. Queda pendiente comprobar el sonido, los tiempos percibidos y el micrófono reales.
