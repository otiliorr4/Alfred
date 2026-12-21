# Práctica 16B · Conversación libre por voz

Llamas a Alfred, le preguntas lo que quieras y Serena lee la respuesta. La voz se reconoce y se sintetiza en tu equipo. El texto de tu pregunta se envía a OpenAI con el mismo núcleo, la misma personalidad y el mismo permiso que ya usa Alfred. **Cada pregunta puede generar costes.**

## Escucha rápida

Antes de conversar puedes oír solo la voz con textos fijos, sin micrófono, OpenAI ni coste. Para comprobar solo las ganancias del PID, en menos de un minuto:

```powershell
.\.venv\Scripts\python.exe src\escucha16b.py pid
```

Oirás tres frases con «Kp», «Ki» y «Kd», con «Ki» en medio y «Kd» al final. Comprueba que oyes las tres, distintas y en el orden que muestra la pantalla.

La escucha completa dura unos dos minutos:

```powershell
.\.venv\Scripts\python.exe src\escucha16b.py
```

1. Las tres frases de las ganancias.
2. Una respuesta de un tramo, otra de dos y otra de tres. Fíjate en si alguna pausa parece el final de la respuesta y en si se pierde alguna palabra.
3. El mismo texto con tres ritmos: A, el anterior de 1.05, el actual de 1.10 y B, de 1.12. Di si el actual te resulta cómodo y si entendiste las cifras.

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

**Si no reconoce tu «Alfred»,** la ventana te dirá qué oyó. Pulsa **F9** para preguntar sin decir el nombre y sigue con la prueba. Si lo pulsas nada más empezar, primero mide el ruido durante uno o dos segundos. En la 16A Small escribió «Alfredo» en las dos llamadas de una serie real, así que puede ocurrir a menudo. Aquí «Alfredo» no saluda y el resumen cuenta cuántas veces pasó.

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
| silencio entre tramos | Estimación entre la última voz de un tramo y la primera del siguiente. No incluye el retardo de las bocinas |
| preparación | Lo que tardó en estar listo el siguiente tramo mientras sonaba el anterior |

«Sin saludo» cuenta lo que se oyó y no activó la pregunta. La primera línea separa las respuestas reproducidas por voz de las que solo dejaron el aviso de pantalla, con el motivo agregado. «Reproducidas por voz» indica que la lectura terminó, no que se entendiera cada palabra.

## Qué se lee en voz alta

La pantalla muestra siempre la respuesta original. Serena lee una copia adaptada, completa o nada.

- **Se adapta** solo lo que tiene una lectura clara: las ganancias Kp, Ki y Kd, que se deletrean «ka pe», «ka i» y «ka de», negritas, comillas, grados, porcentajes, unidades comunes tras una cifra, intervalos con unidad, el signo menos y los decimales. «-5 °C» se lee «menos 5 grados Celsius». Sin este cambio Serena omitía el signo y confundía cifras como «0.25». Tras «ka i» se añade una pausa breve antes de «y», porque las dos «i» seguidas se fundían en una. Otras siglas no se deletrean.
- **Queda en pantalla** si supera 320 caracteres (*longitud*) o no cabe en tres tramos (*límite de tramos*), si tiene enlaces o código, si menciona claves o números largos (*contenido protegido*), si una cifra admite dos lecturas, como «1.500» (*cifra ambigua*), o si trae otros símbolos (*formato*).
- Una frase larga se divide en una coma o ante palabras como «porque». Nunca se lee solo una parte y no se pide otra versión a la IA.
- Mientras suena un tramo se prepara solo el siguiente. Si falla, se avisa de que la respuesta completa está en pantalla.

## Verificación

Las pruebas automáticas usan el núcleo real con proveedor, voz y dispositivos simulados. En un ensayo con Small, Silero y Serena reales, audio sintético a velocidad real y una IA simulada se completaron dos intercambios. «Alfredo» se rechazó y una pregunta de 24 palabras se transcribió entera.

| Etapa | Primera | Segunda |
| --- | --- | --- |
| saludo | 2.84 | 2.66 |
| pausa | 1.03 | 1.02 |
| Small | 2.16 | 1.74 |
| Serena | 1.61 | 0.81 |

### Primera prueba física

Con micrófono USB y OpenAI, tres respuestas de tres consultas. Dos quedaron en pantalla y una se leyó. La mediana hasta la primera salida fue 6.90 s y la IA tardó entre 2.04 y 2.59 s. La mayor molestia fue la pausa de 1.5 a 2 s tras algunos puntos.

### Lectura por tramos, antes y después

Los mismos textos con Serena real y salida simulada, con 0.14 s de apertura según la [práctica 12](PRACTICA12.md). El silencio se calcula con el audio, no con las bocinas.

| Medida | Antes | Ahora |
| --- | --- | --- |
| Silencio entre tramos, mediana | 2.87 s en 8 cambios | 0.46 s en 9 cambios |
| Silencio entre tramos, rango | 2.39 a 3.65 s | 0.31 a 0.47 s |

La causa eran dos esperas sumadas. El siguiente tramo no empezaba a prepararse hasta acabar el anterior, y cada tramo traía cerca de medio segundo de silencio a cada lado. Ahora se conservan 0.32 s entre frases y 0.17 s tras una coma, más la apertura de la salida.

En ocho comparaciones con siete textos, la primera voz salió antes en seis. En uno tardó 0.14 s más, dentro de la variación del equipo, y en otro pasó de 1.38 a 2.57 s. Ese texto empieza con una frase de 30 caracteres, que ahora se une a la siguiente para que no quede un hueco tras ella.

Small transcribió igual, salvo comas, tres lecturas con y sin recorte, incluidas cifras, unidades y una negación.

### Segunda prueba física y ajustes

Con micrófono USB y OpenAI, las tres respuestas se reprodujeron por voz, con 0.44 s de silencio en los dos cambios de tramo. En los textos fijos las pausas sonaron naturales. Entre los ritmos de 1.05 y 1.12, La persona propietaria prefirió uno algo más lento que 1.12. Al enumerar las ganancias del PID oyó «Ki» como una sílaba y le pareció que faltaba «Kd».

- **Ritmo.** La 16B usa ahora 1.10 en el saludo y en las respuestas. Las demás prácticas conservan 1.05. Con los mismos textos, el silencio entre tramos se mantuvo en 0.46 s con 1.05, 1.10 y 1.12.
- **Ganancias.** Al transcribir con Small la voz sintética de «Kp, Ki y Kd», salió «kp y kd»: se perdía «Ki», no «Kd». Es una pista, porque Small añade sus propios errores. Con el deletreo, Small escribe variantes como «capeca y cade», así que la claridad se decide al escuchar.

### Validación final

La persona propietaria distinguió Kp, Ki y Kd y le gustó la pronunciación. El ritmo de 1.10 le pareció algo rápido, pero decidió conservarlo por ahora. La conversación le resultó satisfactoria y la detección de «Alfred» funcionó bien en esa sesión. Esta tanda no tiene resumen numérico, así que no demuestra que hayan desaparecido los rechazos como «Alfredo».

## Límites conocidos

- Se heredan los de la [práctica 16A](PRACTICA16A.md#límites-conocidos), salvo la tolerancia a «Alfredo», «Laura» y «qué día soy», que aquí no se aplica.
- Silero no distingue personas. Tras un saludo, la primera voz que se oiga se toma como la pregunta.
- La IA entrega la respuesta completa antes de que empiece la lectura.
- En enumeraciones técnicas como «Kp, Ki y Kd», la separación entre elementos puede resultar corta y el deletreo apresurado. Una prueba futura debería comparar solo ese espaciado, con el ritmo general fijo y sin alargar todas las comas.
- «Ki» se deletrea como ganancia también fuera de un contexto técnico.
- Se mantienen F9 y la activación estricta. Si vuelven los rechazos frecuentes, conviene un diagnóstico aparte con llamadas intencionales y controles separados.
- La entonación depende del perfil M5. El adaptador actual solo permite cambiar el ritmo, los pasos de síntesis y la semilla. Una voz más expresiva queda para otra práctica.
