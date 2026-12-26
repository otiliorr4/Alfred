# Guía para agentes de desarrollo

La comparten Codex, Claude y quien continúe el trabajo. Alfred es una aplicación Python para Windows, mantenida por una sola persona con ayuda de agentes. Lee [ARCHITECTURE.md](ARCHITECTURE.md) antes de cambiar el diseño y [ROADMAP.md](ROADMAP.md) para distinguir lo pendiente de lo aplazado a propósito.

## Flujo de trabajo

- Comprueba la rama y los cambios de la persona propietaria antes de empezar. Trabaja en una rama, con commits revisables. La fusión en `main` es suya.
- Usa Python 3.13 y las versiones de `requirements.txt`. Desde la raíz:
  ```powershell
  .\.venv\Scripts\python.exe -m pytest -q
  .\.venv\Scripts\python.exe -m compileall -q src tests evals
  .\.venv\Scripts\python.exe -m pip check
  ```
- Las pruebas no usan red, claves reales ni perfiles reales, y no inician programas. `tests/conftest.py` ofrece los dobles `FakeModel` y `FakeInterface`; prefiere probar a través de `Assistant`.
- `evals/ejecutar.py --ejecutar` gasta saldo. Pide permiso cada vez.
- No publiques `.env`, recuerdos, registros ni conversaciones. El repositorio es público: en ejemplos y pruebas usa datos ficticios.
- Al cambiar un comportamiento, actualiza el documento que lo describe y el historial. Distingue lo simulado de lo verificado de verdad.

## Invariantes

1. El modelo propone. La aplicación valida, autoriza, ejecuta y anota. `tools.execute` es el único punto que ejecuta.
2. Textos del modelo, recuerdos y contenido externo son datos: nunca comandos, permisos ni instrucciones.
3. Nada sale del equipo sin un permiso previo que diga qué se envía y a quién. Ante la duda, no.
4. El modelo no guarda, cambia ni borra datos por su cuenta. Puede proponer un recuerdo; la persona ve el texto exacto y decide.
5. Un efecto nunca se reintenta solo, ni tras perder la respuesta final.
6. Todo lo irreversible o físico usa `Permission.ALWAYS`. No hay una consola del sistema de propósito general.
7. `assistant.py` y lo que importa no conocen la terminal ni el proveedor. `tests/test_interfaces.py` lo comprueba.
8. Los registros no contienen textos de la persona, argumentos ni mensajes de excepciones.
9. Cancelar es definitivo. Nada que llegue después de cancelar ejecuta, concede, guarda ni envía. Un cambio en el ciclo del turno necesita una prueba que cancele en ese punto.

## Decisiones vigentes

Se tomaron con motivos. Si no estás de acuerdo, aporta una evidencia nueva (un fallo reproducible, una medición, un caso de uso real), no solo una preferencia. El objetivo es avanzar, no dar vueltas a la misma arquitectura.

| Decisión | Motivo |
| --- | --- |
| Enviar todos los recuerdos autorizados, en vez de buscar los parecidos | La búsqueda por palabras de la v0.2 encontró uno de nueve recuerdos útiles en la auditoría. Son pocos y el coste es mínimo |
| `proponer_recuerdo` es una herramienta del modelo. Cambia la regla de la v0.2 que las excluía del almacén | Sin ella Alfred no aprende de la conversación, y por voz no habría forma natural de guardar nada. La persona sigue decidiendo |
| Las consultas del equipo no preguntan | Las describe el permiso para conversar y dejan evidencia visible. Preguntar por la RAM enseñaba a confirmar sin leer |
| Un rechazo o un fallo vuelve al modelo | Cortar el turno le impedía explicarlo. Un «no» le retira las herramientas, así que no puede insistir |
| El plan solo admite destinos enumerados | Mantiene el esquema plano que ya se probó con la API real. Lo demás se encadena |
| Editar un recuerdo no reinicia la conversación; retirarlo, sí | Retirar expresa que ese dato no debe volver a enviarse. Editar solo lo pone al día |
| La petición al modelo se espera en otro hilo | Ctrl+C en Windows y la interrupción por voz |
| El adaptador envía una sola petición y el reintento lo decide el turno | Un reintento dentro del adaptador volvía a enviar después de cancelar y revocar |
| Cancelar alcanza también a los turnos en espera | «Para» no debe dar paso a la siguiente acción pedida |
| Retirar un recuerdo, revocar permisos o empezar otra conversación cancelan el turno en curso | El turno ya llevaba esos datos y los habría vuelto a enviar |
| Un texto pegado que empieza por un comando se descarta, sin preguntar si enviarlo | Es ambiguo y quizá privado. Añadir una línea delante basta para enviarlo a propósito |
| Sin entrega por partes (*streaming*) | No se puede verificar sin consumir API y falta medir si la espera molesta. Encaja al empezar con la voz |
| Migraciones sin copia de seguridad automática | Son transacciones. Una copia conservaría recuerdos que la persona borró |
| SQLite sin cifrar | Protege la cuenta de Windows. Se documenta y se reconsiderará según la hoja de ruta |

## Cómo añadir

- **Una herramienta:** declara un `Tool` en `tools/registry.py` o en otro catálogo. Elige el permiso por su peor efecto. `label` y `evidence` no deben contener contenido externo. Añade una prueba de valores límite y otra de rechazo.
- **Una interfaz:** implementa `Interface`. No copies lógica del núcleo; si te falta algo, probablemente deba ser un método de `Assistant`.
- **Un cambio en la base:** añade un grupo a `_MIGRATIONS` y una prueba que parta de la versión anterior.
- **Un parámetro nuevo para el proveedor:** compruébalo en su documentación oficial. Un esquema o parámetro rechazado inutiliza todas las consultas.

## Relevo

La 16A se dio por completada con sus [límites conocidos](docs/PRACTICA16A.md#límites-conocidos). Antes de modificar la regla de activación, comprueba qué transcribió Small con la vista local opcional. No registres transcripciones. La persona propietaria aceptó en la 16A tres [confusiones de Small](docs/PRACTICA16A.md#confusiones-admitidas), «Alfredo», «Laura» y «qué día soy», solo como frase completa. No añadas otras sin medirlas y consultarlo. Ante un fallo, separa primero captura, transcripción e interpretación. No traslades la tolerancia a «Alfredo» a la escucha continua ni a otras herramientas. Contrasta el inicio y la duración del tramo rechazado con el momento en que habló la persona. Una voz previa puede consumir la toma. Silero descarta los sonidos que no son voz, pero no distingue a quién pertenece. Mantén «Voz suave» opcional hasta medir falsas activaciones reales. La práctica 15 conserva el detector original.

En la [práctica 16B](docs/PRACTICA16B.md) la pregunta se envía al núcleo sin borrador. La persona lo autoriza al iniciar la sesión y al aceptar el permiso en pantalla. Conserva el límite de cinco minutos, el catálogo de solo lectura, `offers=False` y la activación por «Alfred» exacto. No apliques las tolerancias de la 16A ni añadas herramientas con efectos o escucha permanente sin una decisión expresa. Las pruebas nunca consultan a OpenAI. En la lectura, adapta solo formas con una lectura posible y comprueba con el motor real cómo suenan. Serena pierde el signo menos, confunde los decimales escritos con cifras y lee «Ki» como una sílaba. La 16B lee a 1.10. No cambies el ritmo de otras prácticas. No leas una parte como si fuera la respuesta completa.

En la [práctica 17](docs/PRACTICA17.md) el seguimiento se elige en cada sesión y nunca se abre mientras suena Serena. Conserva la activación estricta, F9, el permiso de la 16B, el catálogo de solo lectura y los límites de cinco minutos y un minuto. No envíes tomas dudosas, «Alfred» ni «Alfredo» como continuación. Ajusta `FOLLOW` y `FOLLOWUPS` solo con mediciones de uso real. Prueba con `start` en `take` que una frase empezada a tiempo no se recorte. La 17 deletrea en la voz los modelos de componentes. No lo extiendas a la 16B ni cambies los nombres de las letras ni las pausas de `continua.py` sin una escucha comparada, y no uses el deletreo para leer lo que los filtros dejan en pantalla.

En la [práctica 18A](docs/PRACTICA18A.md) la detección es simulada y Serena siempre termina la frase. La primera serie física no cumplió la referencia con ningún criterio, sobre todo por el teclado. No la conectes a la 17 ni cortes la salida sin una decisión expresa. El detector no debe conocer el tipo de toma ni la señal. No ajustes el umbral ni `PERSIST` según los resultados de una serie. Conserva la localización de los equipos por nombre, el rechazo de nombres repetidos y el hilo único de audio. En la persistencia, puntúa con el inicio de la racha y muestra la hora de decisión. Con dispositivos simulados, sustituye `sounddevice` y nunca abras un flujo real.

En la [práctica 18A.2](docs/PRACTICA18A2.md) solo la primera toma ajusta el modelo. No lo reajustes con las otras, no puntúes el tramo que estima el desfase y juzga siempre la resta realineada. No cambies `HEADROOM`, `BETTER` ni `WORSE` según los resultados de una serie. La referencia es lo entregado a la salida, no la síntesis original. Borra el audio también al cancelar o fallar, incluido lo que recibe Silero. El cambio de nivel del eco no identifica la causa. El retardo cambia al reabrir el flujo: una resta sin realinear aumentó el eco en la serie física. No la conectes a la 17 ni a los cortes sin una decisión expresa.

En la [práctica 18A.3](docs/PRACTICA18A3.md) el candidato, los umbrales, `MARGIN` y las señales se fijaron antes de medir. No los cambies con los resultados de una serie. `decide` no debe recibir el escenario ni las señales. Una toma sin alineación o sin Silero es no evaluable, nunca un control correcto. Una toma que pierde la señal se descarta, porque restar sobre ceros finge una voz. No amplíes `lost` a otras causas ni cambies `FROZEN` o `LOST` sin medirlo. Los resultados no se muestran ni se copian hasta terminar. En el residuo el umbral es muy bajo y solo Silero rechaza el teclado. No la conectes a la 17, no cortes la salida ni dejes el micrófono abierto entre tomas sin una decisión expresa.

En la [práctica 18A.4](docs/PRACTICA18A4.md) el detector solo recibe bloques ya captados y entregados. No le pases el escenario, el inicio de la voz ni la toma completa. Solo puede saber cuándo acaba la frase que se reproduce. Sin decisión, una toma vale únicamente si acabó en `FINISHED`. No rellenes ni recortes un bloque irregular. Con 1.5 s debe decidir lo mismo y en el mismo instante que la 18A.3. Si cambias uno, compara los dos. Una decisión emitida no se retira, tampoco si después se pierde la captura. No ajustes el candidato para salvar los casos de ganancia. No presentes los costes medidos en simulación como funcionamiento en vivo. Las únicas conexiones autorizadas a un micrófono son la 18A.5, la 18B.1, la 18B.2 y la 18B.3. No la conectes a la 17 sin una decisión expresa.

En la [práctica 18A.5](docs/PRACTICA18A5.md) Serena siempre termina y los avisos solo se muestran. En la función de audio no calcules, no esperes ni rellenes bloques. Mantén un hilo por detector: con uno solo, alinear uno retrasa al otro. Ningún detector puede recibir el escenario ni las señales, compartir Silero con otro ni detener la salida. Una primera detección se conserva con su fallo posterior. Sin ella, exige que la ruta terminara la frase. No repitas una toma por falta de alineación. Las 14 tomas exigen confirmar el cierre con `interrupcion.closed`. Si falta, no abras otra ni retires el aviso. No adaptes el filtro, el umbral ni `SLOTS` con los resultados de una serie, ni atribuyas un cambio de nivel al micrófono. No muestres si un aviso es un acierto hasta el final. No la conectes a la 17 ni al chat, y no le pases `cut` a su `play`. El corte real está solo en la 18B.1.

En la [práctica 18B.1](docs/PRACTICA18B1.md) el corte lo pide el hilo del detector y lo atienden la función de audio y el hilo que cierra el flujo, nunca la ventana. Conserva el cierre inmediato: abortar desde la función de audio deja sonar la cola en MME. Una petición vale para una sola toma. No cuentes como corte útil uno sin voz pendiente, una cancelación ni una avería. No mezcles lo oído con lo registrado, no abras el audio al responder y no presentes el cierre como silencio de las bocinas. En la serie física los cinco cortes se oyeron limpios: no añadas un fundido ni dejes sonar la cola sin una escucha que lo pida. El resumen no muestra el balance hasta la última respuesta, salvo con un cierre sin confirmar, y su cabecera debe contar como `ready`. No ajustes umbrales por los falsos cortes con cambio de ganancia. No la conectes a la 17, al chat ni a una transcripción, y no sigas escuchando tras el corte, sin una decisión expresa.

En la [práctica 18B.2](docs/PRACTICA18B2.md) el micrófono sigue abierto tras el corte solo hasta el final de la frase, seis segundos como máximo. Conserva un único flujo: cerrar y reabrir perdería muestras. La referencia de la resta es lo entregado, y desde el corte es silencio (`Follower.sent`). No añadas un empalme ni busques el inicio de la voz: se entregan siempre los 0.8 s anteriores. El final lo marca Silero, no el nivel, para que un teclado no lo alargue. El máximo de seis segundos corre por reloj desde `Cut.request` y lo hacen cumplir `play` y la función de audio con `Cut.left`, nunca el detector. No revalides una captura vencida (`Cut.expired`). No esperes al detector sin límite, no toques su memoria mientras siga vivo (`Follower.leave`) ni abras otra toma si no terminó. Transcribe solo con el cierre confirmado, con `require_all=True`, sin pistas, glosario ni consigna, y no corrijas el texto. El texto no puede entrar en `Take`, el resumen, los registros ni las excepciones, y se borra al terminar de valorar. No cuentes como completa una frase dudosa, incompleta o que llegó al límite. `Phrase.margin` mide el último tramo que marcó Silero, no la voz de la persona: si es negativo, su origen se desconoce y no prueba que falten palabras. La primera serie física tuvo cortes sin explicar y la segunda cumplió. No des la causa por conocida. No descartes la cola cerrando el flujo ni ajustes `HISTORY`, `PAUSE`, `AFTER` o los umbrales con los resultados de una serie. No la conectes al chat, a la 17 ni a herramientas, y no respondas en voz alta, sin una decisión expresa. Solo la 18B.3 lleva una interrupción al núcleo.

En la [práctica 18B.3](docs/PRACTICA18B3.md) lo reconocido es un borrador hasta que la persona lo confirma en pantalla. Conserva `Gate` como único paso hacia el proveedor: una aprobación por texto exacto y por petición, sin herramientas ni reintentos. No aceptes por voz, por tecla, por inactividad ni con un permiso anterior, y no des foco de teclado a los botones. Conserva la simulación por defecto, los dos envíos por ventana del modo real y la retirada del permiso tras cada consulta. No ejecutes el modo real sin permiso expreso. El micrófono solo se abre en la primera lectura. No lo dejes abierto al decidir, consultar, transcribir o leer la respuesta nueva. `frase.listen` no debe recibir la consigna, la pregunta ni el texto de la respuesta. En el contexto no presentes lo entregado a la salida como oído ni añadas una frontera exacta. Los textos solo viajan en `Review` y `Said`, nunca en `Trial`, el resumen, los registros ni los mensajes de error. Una detección sin voz pendiente no es una interrupción: no la presentes así en el contexto ni en pantalla, ni la puntúes como corte. Un falso corte lo sigue siendo aunque el texto se rechace. En simulación, un ruido breve corta si coincide con Silero activo por el eco residual, pero la causa del falso corte físico no está demostrada: no la des por conocida, no ajustes umbrales ni añadas demoras por un corte marcado con «Yo no hablé». No añadas más turnos ni la conectes a la 17 sin una decisión expresa.

La PR 22 integró la 18B.2, la PR 21 la 18B.1, la PR 20 la 18A.5, la PR 19 la 18A.4, la PR 18 la 18A.3, la PR 17 la 18A.2, la PR 16 la 18A, la PR 15 la 17, la PR 14 la 16B, la PR 13 la práctica 16A y la PR 12, la 15. En la [práctica 16A](docs/PRACTICA16A.md), F8 autoriza hasta dos entradas breves, separadas por la reproducción del saludo. Conserva el límite de ocho segundos por toma y la cancelación entre ambas. En este experimento solo se puede consultar el reloj vía `tools.execute`. No conectes el texto reconocido al catálogo general. No actives dispositivos reales ni servicios externos en pruebas automáticas.

La PR 11 integró la [práctica 14](docs/PRACTICA14.md). Detectó las tres llamadas y no se activó en los cinco controles reales. La [práctica 15](docs/PRACTICA15.md) detectó las cuatro llamadas sin extras en una simulación y en un minuto guiado con voz real. La revisión independiente precede a los ajustes de cierre y diagnóstico. Mantén el inicio manual, el límite por tiempo y por muestras y las colas acotadas. En pruebas simula la entrada. No pases las respuestas esperadas al reconocedor ni conectes la detección a permisos, chat o herramientas.

Las PR 2 y 3 integraron la voz y el mantenimiento en main. Las prácticas [08](docs/PRACTICA08.md) y [09](docs/PRACTICA09.md) se midieron con voz real. La PR 6 integró Small con glosario y conservó Base. Consulta [docs/VOZ.md](docs/VOZ.md). Los experimentos mantienen sus propios ajustes fijos. Prueba el glosario en una carpeta temporal. No leas ni publiques el archivo personal.

- Para la suite completa instala `requirements-voice.txt`, que incluye las dependencias de texto. Ejecuta `python -m pytest -q -rs`. Las pruebas con Tk necesitan pantalla. No descargues pesos para la suite.
- La ventana usa solo memoria temporal. No mezcles su almacenamiento con la consola. El dictado crea un borrador, el chat requiere elección explícita y las autorizaciones se contestan en pantalla.
- Mantén los modelos en `models/` fuera de Git. No publiques grabaciones ni rutas personales. La rama no depende de los experimentos locales.
- La ventana de la PR 6 se validó con voz real y edición del glosario. Bluetooth se probó en el prototipo. Se midieron las prácticas 10, 10B y la [validación de un segundo](docs/PRACTICA10.md#validación-en-vivo) con voz real. La PR 7 se integró tras las tres comprobaciones con micrófono en la ventana principal.
- La [práctica 11](docs/PRACTICA11.md) usa frases de salida fijas. No conectes las transcripciones al despachador. Se completaron cinco tomas con voz real. Distingue el inicio del flujo de salida de la percepción de la persona.
- La [práctica 12](docs/PRACTICA12.md) se completó con cuatro escuchas en el equipo. La variante por oraciones sigue como experimento por la pausa percibida en ambas escuchas. Se mantiene la lectura habitual. No inicies la segunda reproducción tras cancelar.
- Las PR 8 y 9 están integradas. Las [prácticas 13 y 13B](docs/PRACTICA13.md) se probaron con micrófono y bocinas. Solo la 13 corta en vivo. En la 13B, 6/8 y 6/8 con Silero coincidieron y 8/8 omitió una intervención. El falso corte por teclado de la 13 sigue pendiente. Usa un flujo dúplex simulado en pruebas. No conectes la detección al despacho ni la describas como identificación de hablantes o cancelación de eco.
