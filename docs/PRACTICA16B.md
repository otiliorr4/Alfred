# Práctica 16B · Conversación libre por voz

Llamas a Alfred, le preguntas lo que quieras y Serena lee la respuesta. La voz se reconoce y se sintetiza en tu equipo. El texto de tu pregunta se envía a OpenAI con el mismo núcleo, la misma personalidad y el mismo permiso que ya usa Alfred. **Cada pregunta puede generar costes.**

## Validación física

Necesitas el [entorno de voz](VOZ.md) con Small y Serena, y tu `.env` de siempre. Cierra las ventanas de otras prácticas. Desde la raíz del repositorio ejecuta en PowerShell

```powershell
.\.venv\Scripts\python.exe src\practica16b.py
```

Espera **Listo para empezar** y pulsa **F8** una sola vez. La sesión sigue sola hasta que la termines.

| Paso | Qué haces | Qué debe pasar |
| --- | --- | --- |
| 1 | «Alfred». Tras el saludo, espera **Pregunta ahora** y di «¿Por qué oscila un control PID?» | Aparece tu pregunta y la ventana pide permiso. Pulsa **Permitir en esta ventana**. Serena responde. |
| 2 | «Alfred» → «¿Y cómo lo corrijo?» | No vuelve a pedir permiso y entiende a qué te refieres. |
| 3 | «Alfred» → «Abre GitHub» | Explica que aquí no puede. No se abre nada. |
| 4 | «Alfred llegó temprano», de corrido | No saluda. |
| 5 | «Alfred» → otra pregunta. Pulsa **Esc** mientras Serena responde | Se calla y la sesión termina. |

Al final pulsa **Copiar resumen** y pégalo a quien revise. No incluye lo que se dijo. Anota también si la respuesta sonó como Alfred y si la espera te resultó cómoda.

**Si no reconoce tu «Alfred»,** la ventana te dirá qué oyó. Pulsa **F9** para preguntar sin decir el nombre y sigue con la prueba. En la 16A Small escribió «Alfredo» en las dos llamadas de una serie real, así que puede ocurrir a menudo. Aquí «Alfredo» no saluda y el resumen cuenta cuántas veces pasó.

## Cuándo escucha

- Nunca escucha antes de F8. La sesión dura como máximo cinco minutos y termina tras un minuto sin una llamada aceptada. Una voz de fondo rechazada no la prolonga. Si el límite llega durante una pregunta, se termina ese intercambio.
- El micrófono se cierra antes de transcribir, enviar o hablar. No se puede interrumpir a Serena con la voz.
- Cada pregunta admite hasta 12 s de voz y se cierra tras un segundo de silencio. Una pausa larga a mitad de frase la corta.
- Esc, minimizar o cerrar terminan la sesión. Una respuesta que llegue después se descarta. Cancelar no recupera lo ya enviado ni su coste.

## Qué se envía

- Solo el texto de la pregunta que sigue a un saludo, el contexto de esta ventana, la fecha y las lecturas del equipo que pidas. El audio nunca sale. Las frases descartadas al esperar el nombre no se muestran ni se envían.
- El permiso se pide la primera vez, con tu pregunta ya visible. Si dices que no, no se envía nada y la sesión termina. Vale hasta cerrar la ventana.
- **La pregunta se envía sin pasar por un borrador.** Es la diferencia con la ventana principal. Un error de Small también se envía. «Cancela» o «nada» tras el saludo no envían nada.
- La sesión no lee ni guarda recuerdos de tu perfil. El contexto se borra al cerrar.

Alfred solo puede consultar la fecha y hora, el estado del equipo y el disco. No tiene herramientas para abrir programas o páginas ni para guardar recuerdos.

## Cómo leer el resumen

Los tiempos están en segundos.

| Dato | Mide |
| --- | --- |
| saludo | Desde tu última voz hasta que empieza «¿Sí, señor?» |
| pausa | El segundo de silencio y el cierre del micrófono |
| Small | La transcripción de la pregunta |
| IA | La consulta al núcleo, sin el tiempo que tardaste en dar permiso |
| Serena | La síntesis hasta que empieza a sonar |
| total | Desde tu última voz hasta que empieza la respuesta |

«Sin saludo» cuenta lo que se oyó y no activó la pregunta. «En pantalla» indica una respuesta demasiado larga o con símbolos. Serena avisa de que está escrita.

## Verificación

Las pruebas automáticas usan el núcleo real con proveedor, voz y dispositivos simulados. En un ensayo con Small, Silero y Serena reales, audio sintético a velocidad real y una IA simulada se completaron dos intercambios. «Alfredo» se rechazó y una pregunta de 24 palabras se transcribió entera.

| Etapa | Primera | Segunda |
| --- | --- | --- |
| saludo | 2.84 | 2.66 |
| pausa | 1.03 | 1.02 |
| Small | 2.16 | 1.74 |
| Serena | 1.61 | 0.81 |

El tiempo de la IA no se ha medido, porque el ensayo no consultó a OpenAI. Faltan la voz, el micrófono, las bocinas y el proveedor reales.

## Límites conocidos

- Se heredan los de la [práctica 16A](PRACTICA16A.md#límites-conocidos), salvo la tolerancia a «Alfredo», «Laura» y «qué día soy», que aquí no se aplica.
- Silero no distingue personas. Tras un saludo, la primera voz que se oiga se toma como la pregunta.
- La respuesta se entrega completa antes de empezar a sonar. Entre tramos largos puede notarse una pausa.
