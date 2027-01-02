# Práctica 18B.4 · Una conversación con interrupciones

Dices «Alfred» una vez y conversas en tres turnos. Preguntas cómo mide la posición un encoder incremental. A mitad de la respuesta dices «Espera, ¿y si fuera magnético?»: Serena se calla, revisas el texto y lo confirmas. Cuando termina de responder, preguntas «¿Cómo conectaría ese último al ESP32?» sin volver a llamarla. La consulta lleva los dos turnos anteriores. **El objetivo es que Alfred entienda que «ese último» es el magnético.** En un [ensayo real](#ensayo-real), la persona confirmó que la tercera respuesta mantuvo el contexto.

Une lo que ya estaba probado por separado: la llamada y el seguimiento de la [práctica 17](PRACTICA17.md), la escucha durante la lectura de la [18B.2](PRACTICA18B2.md) y la confirmación de la [18B.3](PRACTICA18B3.md). Las tres siguen igual y se pueden ejecutar. No cambian el detector, sus umbrales, Serena ni Small. No hay herramientas, recuerdos ni escucha permanente.

## Hacer la prueba

Con el [entorno de voz](VOZ.md), Serena, Silero y Small instalados:

```powershell
.\.venv\Scripts\python.exe src\practica18b4.py
```

Arranca en **SIMULACIÓN**, sin red, claves ni costes. La primera respuesta es siempre la misma y las demás cuentan qué mensajes llegaron. Al terminar, la ventana muestra lo que recibió el proveedor, en orden. Sirve para comprobar los turnos y el contexto. **No demuestra que Alfred entienda «ese último».**

1. Elige el micrófono USB y las bocinas, con un volumen algo mayor de lo habitual. No los cambies después.
2. Haz con F8 las dos tomas de preparación, en silencio.
3. Lee en qué momentos se abrirá el micrófono y pulsa F8.
4. Di «Alfred», espera el saludo y haz la primera pregunta. F9 pregunta sin llamar.
5. Con «Ya puedes interrumpir», haz la segunda. Revisa el texto y pulsa «Confirmar».
6. Deja que Serena termine. La ventana te lo recuerda durante la segunda lectura. Con «Puedes seguir», haz la tercera.
7. Pulsa F8 para el control: pregunta algo y después quédate en silencio.
8. Pulsa «Copiar resumen».

El orden no importa. También puedes seguir primero e interrumpir después. Esperar en la segunda lectura es solo un consejo: puedes interrumpir otra vez y también se completan los tres turnos. Entonces el resumen dice que quedó sin probar el seguimiento y no da la prueba por cumplida, porque pide las dos cosas.

### Modo real, opcional

```powershell
.\.venv\Scripts\python.exe src\practica18b4.py --real
```

Usa el proveedor ya configurado y **puede generar costes**. Son las dos preparaciones y una conversación, con **tres consultas como máximo en toda la ventana**, contando las que fallen. Repetir, reiniciar o cancelar no las renueva. **Cada texto se confirma con el botón**, también la primera pregunta y el seguimiento. La clave se lee al confirmar la primera.

La configuración es la de siempre: `.env` en la raíz del repositorio, creado a partir de `.env.example`. La práctica no pide otra clave ni otro ajuste.

## Cuándo escucha

F8 autoriza una conversación, y el panel dice siempre si el micrófono está abierto.

| Momento | Micrófono | Límite |
| --- | --- | --- |
| Esperar «Alfred» | Abierto | Un minuto. F9 lo salta |
| El saludo | Cerrado | |
| Tu pregunta | Abierto | Hasta una pausa, quince segundos como máximo |
| Transcribir, decidir y consultar | Cerrado | Dos minutos para decidir y uno para la IA |
| Serena lee y aún puedes continuar | Abierto | Lo que dure. Si la interrumpes, seis segundos desde el corte |
| «Puedes seguir» | Abierto | Seis segundos para empezar a hablar y, si hablas, hasta una pausa |
| La última respuesta, los avisos y lo que queda en pantalla | Cerrado | |

- Cada escucha abre su propio flujo y el siguiente espera a que el sistema confirme el cierre. Nunca hay dos abiertos.
- Una conversación admite la pregunta y **dos continuaciones**, sean interrupciones o seguimientos. Al gastarlas, la última respuesta se lee con el micrófono cerrado y ahí termina.
- «Alfredo» no la inicia, salvo que Small lo escriba como «Alfred».
- El seguimiento se puede desactivar antes de empezar. Sin él aún puedes interrumpir.
- El límite es de cinco minutos para empezar a escuchar. Se mira justo antes de cada apertura, también después del saludo. Pasado ese tiempo el micrófono no se abre otra vez. Una pregunta que empezó a tiempo no se acorta.
- Una respuesta que no se puede leer completa queda en pantalla y no abre el micrófono. Una lectura de menos de 5 s o más de 30 no se puede interrumpir, pero sí seguir.

**Entre el final de una lectura y «Puedes seguir» hay cerca de un segundo sin oírte.** Es la cola de la voz de Serena, el cierre y la nueva apertura. Si sigues hablando cuando se abre, falta el principio y no se envía nada. **Si haces una pausa justo ahí, el programa puede recibir solo el final de la frase** y tomarlo por una entera. Espera la señal.

## Qué se envía

En simulación, la primera pregunta y el seguimiento pasan solos al proveedor de prueba, dentro del equipo. **Una interrupción siempre espera tu clic, en los dos modos**: puedes corregirla, descartarla o decir «Yo no hablé». En modo real esperan todos los textos. No sirven la voz, Enter, un doble clic, dejar pasar el tiempo ni un permiso anterior.

Antes de confirmar, la ventana dice qué viaja con el texto: tus mensajes anteriores de esta conversación, sus respuestas, los avisos de lecturas interrumpidas, la fecha y la hora. **Nunca viaja audio.**

- El hilo solo contiene lo que se envió y se respondió, en orden y una vez. Un texto descartado, dudoso o caducado no entra.
- Si cortaste una respuesta, el hilo lleva el aviso de la 18B.3: qué parte se entregó a las bocinas y que no consta hasta dónde se oyó. Si te detectó cuando ya se había entregado entera, el aviso es otro y no habla de corte.
- Cada conversación empieza vacía. El hilo se borra al terminar, y el proveedor de prueba suelta entonces lo que recibió. En la ventana se ve hasta que empiezas otra conversación o la cierras.

## Cómo termina

- **«Eso es todo»**, «Termina la conversación», «Cancela» o «Para» terminan sin consultar nada, dichas como frase completa. «No termines la conversación» no es una despedida y se trata como cualquier otra frase. «No» a solas también es texto: no autoriza ni cancela nada.
- Si nadie sigue en seis segundos, termina.
- Si suena algo que no acaba a tiempo, termina por «continuación incompleta». No se envía nada. Puede haber sido un ruido, así que no cuenta como silencio y el control no se da por bueno.
- Si descartas, caduca la decisión, no se entiende lo que dijiste o falla algo, **también termina**. No repite la lectura, no vuelve a escuchar y no reutiliza el texto.
- Mientras no haya una primera pregunta, un intento fallido vuelve a esperar «Alfred».
- Esc, minimizar o cerrar detienen la voz y la escucha y anulan la confirmación. Lo que llegue tarde se descarta. Si un texto ya había salido, la ventana lo dice y no afirma que se deshaga.
- Si el sistema no confirma que el micrófono se cerró, o el detector se atasca, no se abre otra vez.

## Qué cuenta el resumen

- El modo, por qué terminó y, de cada turno, su origen, qué pasó con el texto y cómo se leyó la respuesta.
- Los segundos de Small, de la IA y hasta la voz de Serena. **Tu decisión y lo que tardas en empezar a hablar van aparte: son tu tiempo, no latencia.**
- Cortes, peticiones y cierres de toda la ventana. De los textos mostrados, cuántos confirmaste, descartaste, rechazaste con «Yo no hablé» o caducaron. Si pulsas «Yo no hablé» sin que hubiera texto, solo cuenta como detección que no provocaste.
- Si se completaron los tres turnos por un solo camino, qué quedó sin probar.
- Si marcas «Yo no hablé», también cuánto superaba el sonido el umbral y en cuántas ventanas del último segundo marcó voz Silero. Son números que el detector ya calculaba. No llevan audio, no explican la causa y no cambian ninguna decisión.

No contiene frases, nombres de equipos ni rutas. Un error aislado no obliga a repetir la serie: repite solo ese paso.

## Resultados simulados

A ritmo real, con la ventana, Serena, Silero y Small reales. El equipo, la sala, la persona y el proveedor eran simulados. Lo que suena en una lectura sigue sonando, con su cola, en la escucha siguiente.

| Escenario | Resultado |
| --- | --- |
| La guía de arriba: interrumpir y seguir, 48 kHz | Tres turnos, un corte. La tercera petición llevó los dos turnos anteriores y el aviso |
| Seguir y luego interrumpir, 44.1 kHz | Tres turnos, un corte |
| Dos interrupciones | Tres turnos, dos cortes. La última respuesta, con el micrófono cerrado |
| Descartar la interrupción | Termina. Una sola petición |
| F9 y después silencio | Termina sola |
| Teclear al aparecer «Puedes seguir» | Termina sin enviar nada |
| Hablar justo antes del final de la lectura | Se oye entera como detección al final y espera el clic. No se presenta como corte |
| Hablar cuando la lectura ya acabó y aún no ha salido la señal | Dos casos. Se descarta con un aviso, sin enviar nada |
| Hablar 0.5 y 1 s después de la señal | Cuatro seguimientos completos |
| «Alfredo» en lugar de «Alfred» | **La conversación empezó**, porque Small escribió «Alfred» |

- En ningún escenario hubo dos flujos abiertos ni un corte sin voz.
- Desde que el texto se pudo enviar hasta la voz de Serena pasaron de 7 a 10 s en la primera respuesta, cuya lectura dura 17 s, y unos 5 s en la segunda. Incluyen 0.8 s de espera ficticia de la IA. Casi todo es preparar la lectura entera. El equipo tenía poca memoria libre.

## Primera serie con micrófono y bocinas

Con el proveedor simulado. **La conversación funcionó por un camino distinto del pedido y el control no se cumplió.**

Lo que consta:

- Una llamada y dos interrupciones confirmadas. Las dos cortaron la lectura. Respondió a los tres turnos y leyó la última respuesta con el micrófono cerrado.
- No hubo ningún seguimiento tras una respuesta. Se probó en la [segunda serie](#segunda-serie-con-micrófono-y-bocinas).
- En el control hubo un corte y la persona marcó «Yo no hablé». No salió otra consulta. La causa no se conoce.
- Cuatro peticiones al proveedor simulado, sin herramientas, y todos los cierres confirmados.

Lo que contó la persona: le resultó natural interrumpir y conversar, supo cuándo se le escuchaba y la espera le pareció cómoda.

No demuestra que Alfred entienda «ese último»: las respuestas eran de prueba. De ella salieron el consejo de esperar en la segunda lectura, la explicación de lo que queda sin probar y el recuento aparte de «Yo no hablé».

## Segunda serie con micrófono y bocinas

También con el proveedor simulado, después de esas correcciones. **La conversación y el control cumplieron.**

- Una interrupción confirmada, que cortó la lectura. La segunda respuesta sonó entera y el seguimiento llegó tras «Puedes seguir». La tercera se leyó con el micrófono cerrado.
- En el control, Serena terminó y nadie siguió.
- Cuatro consultas respondidas y todos los cierres confirmados. Ningún corte sin hablar y ninguna toma repetida, cancelada o fallida.

En el control hubo que repetir el nombre varias veces. La ventana contó rechazos, pero no dice de quién era la voz ni en qué toma ocurrieron. La causa no se determinó y no se aceptan más nombres por ello.

Un control sin cortes no explica el de la primera serie ni descarta otros.

## Ensayo real

Con micrófono, bocinas y OpenAI, **una conversación salió como pedía la consigna**. Se cuenta aparte de las dos series: los tres resultados no forman una tasa de éxito. En este modo no hubo control en silencio.

Lo que consta:

- Una llamada, una interrupción que cortó la primera respuesta y un seguimiento tras la segunda, que sonó entera. La tercera se leyó con el micrófono cerrado.
- Tres textos confirmados y tres consultas respondidas, sin herramientas. Ninguna detección marcada como ajena, ningún descarte, cancelación o fallo, y todos los cierres confirmados.
- Small tardó menos de 2 s con cada frase. Los demás tiempos, redondeados:

| | Primera respuesta | Las otras dos |
| --- | --- | --- |
| Consulta a la IA | 8 s | 3 s |
| Desde que el texto se pudo enviar hasta la voz, con la consulta incluida | 15 s | de 6 a 7 s |

En la primera quedan unos 7 s fuera de la consulta. No se midieron por partes, así que no se sabe a qué se deben.

Lo que contó la persona:

- Valoró bien la interacción y confirmó que la tercera respuesta mantuvo el contexto.
- Una palabra confundida con otra al transcribir perjudicó las dos primeras respuestas. No consta si fue un error o dos, ni su causa.

**Qué no demuestra.** Es un solo caso, con una configuración. El resumen no guarda lo que se envió y nadie ha verificado la exactitud técnica de las respuestas. Tampoco dice nada nuevo sobre los cortes sin hablar.

En un intento previo, una respuesta quedó solo en pantalla. No se repitió y, sin su resumen, no se conoce el motivo.

## Mejoras posteriores

Quedan anotadas, sin empezar:

- **La transcripción de términos técnicos.** Hoy se corrige a mano antes de confirmar. No hay sustituciones automáticas de palabras.
- **El tiempo hasta que empieza la voz**, sobre todo en la primera respuesta. Antes de cambiar nada hay que medir sus partes por separado.
- **El diagnóstico de una respuesta que queda solo en pantalla.** El resumen ya indica el motivo. Si ocurre, cópialo antes de repetir el paso o cerrar la ventana.

## Límites

- **Puede haber cortes sin que nadie hable**. Ocurrió en la 18B.2, la 18B.3 y el control de la primera serie de esta. La causa sigue abierta. Por eso la interrupción espera siempre tu decisión.
- El segundo sin escucha antes de «Puedes seguir». Si dices una frase con una pausa y su primera parte cae ahí, la segunda puede llegar sola. En modo real la ves antes de enviarla. En simulación no sale del equipo.
- Small se equivoca con siglas y nombres técnicos. En la simulación escribió «SP32» por «ESP32». En el ensayo real, la persona notó que una palabra confundida perjudicó dos respuestas. En modo real puedes corregir cada texto antes de confirmarlo. En simulación, el seguimiento no se puede corregir.
- **Small confunde a veces «Alfredo» con «Alfred»**, y entonces la conversación empieza. Con voz sintética ocurrió en 4 de 24 audios. La regla y el reconocedor son los de las prácticas 16B y 17.
- Cualquier voz cercana puede contar como tuya durante una escucha. No se identifica a quien habla.
- La respuesta se prepara entera antes de sonar, para saber qué eco hay que restar. Con una respuesta larga son varios segundos de espera.
- Las respuestas de prueba no dicen nada sobre la comprensión ni la calidad en modo real. Ese modo solo se ha probado en una conversación completa.

## Estado

Probada con dobles, en simulación y con micrófono y bocinas: dos series con el proveedor simulado y, aparte, una conversación con OpenAI. La primera serie tuvo dos interrupciones y un corte sin hablar en el control. La segunda y el ensayo real cumplieron la consigna. La causa de los cortes sin hablar sigue abierta. Cada interrupción espera una confirmación y, en modo real, también cada texto.
