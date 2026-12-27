# Alfred con Claude

@AGENTS.md

Esa guía es la fuente común con Codex: escribe allí lo que deban saber ambos. Aquí solo va lo específico de Claude.

## Entorno

- En una sesión en la nube no hay Windows. Crea el entorno fuera del repositorio y ejecuta `python -m pytest -q` desde la raíz. La prueba de la consola usa una seudoterminal en Linux; la de Windows corre en GitHub Actions.
- El resultado en Windows se consulta en la PR. Una prueba que pasa en Linux no demuestra el comportamiento del teclado en Windows.

## Al revisar

1. Compara la rama con `main` y respeta los cambios de la persona propietaria. No fusiones.
2. Sigue un turno completo: `cli.py` → `assistant.py` → `agent.py` → `llm.py` y vuelta. Comprueba qué sale del equipo y qué queda tras `/nuevo`, `/olvidar`, `/privado` y `/privacidad revocar`.
3. Intenta romper las invariantes: un destino no autorizado al final de un plan, un efecto repetido, un «no» a mitad, un texto pegado sobre una pregunta, un recuerdo privado citado por su identificador.
4. Mide las pruebas introduciendo fallos en una copia, no contando cuántas hay.
5. Ordena los hallazgos por gravedad, con archivo, pasos, efecto y prueba de regresión. Separa defectos de preferencias y de ideas futuras. Si algo ya figura en «Decisiones vigentes» o en «Aplazado a propósito», trae evidencia nueva.

Las pruebas de instrucciones solo comprueban que las reglas estén escritas. Que el modelo las cumpla lo muestran `evals/` y el uso real.

## Práctica 10

La ventana principal adopta el cierre por pausa de un segundo con una opción para captura fija. Revisa `voice/reconocer.py`, `voice/ventana.py` y `test_dictado.py`. Comprueba F8, Esc, falta de actividad, límite, selección de modo y conservación del borrador previo con Small y Base. El cambio de captura no debe alterar permisos ni permitir envíos automáticos.

Verifica que `--validar` aplique un segundo de espera y que el inicio sin argumentos siga en 800 ms. En `test_validacion_pausa.py` se distingue actividad débil de actividad breve. Ningún diagnóstico debe copiar texto reconocido.

En la 10B comprueba que el cierre de 800 ms coincida con el detector en vivo para el mismo audio, que la referencia no corte prematuramente y que el resumen excluya el texto dictado. Revisa `test_margenes.py` y `test_pausas.py`.

Lee [la guía](docs/PRACTICA10.md). Revisa el cierre de `capture._record` con y sin detector, la llegada de audio en bloques irregulares y Esc durante captura o inferencia. Distingue la decisión de cierre por muestras, el tiempo de pared y el corte percibido. Comprueba que el resumen no exporte transcripciones. Usa los dobles de `tests/voice/test_final_frase.py`, `test_ensayo.py` y `test_practica10.py`.

## Integración del dictado

La PR 6 integró el dictado con Small. Sigue `src/voz.py` hasta F8 y el borrador. Verifica la selección de pesos, el modo Base, el archivo de preferencias, la cancelación y las negaciones. Consulta [VOZ.md](docs/VOZ.md), `tests/voice/test_dictado.py` y `tests/voice/test_glosario.py`. Mantén las pruebas aisladas de credenciales, dispositivos, red y del glosario real.

## Práctica 09

Consulta [la guía](docs/PRACTICA09.md) y `tests/voice/test_ajustes.py`. Revisa el orden rotatorio, que los términos sugeridos sean fijos y la separación entre una entrada sin señal, una toma filtrada y una omisión. Confirma que las tres configuraciones solo afectan al experimento. Usa dobles, sin dispositivos, servicios ni descargas.

## Práctica 08

Revisa que ambos motores reciban los mismos recortes, que una transcripción vacía cuente como omisión y que el resumen excluya los textos. Usa los dobles de `tests/voice/test_medicion.py`. No actives el micrófono ni descargues modelos para la revisión.

## Revisión de voz

En la [práctica 18A](docs/PRACTICA18A.md) sigue `cortes.measure` hasta `interrupcion._stream`. Comprueba que la frase se reproduzca completa tras una detección, que la 13 siga cortando y que el detector no reciba el tipo de toma. Intenta que se abra otro micrófono al cambiar la numeración, que se abra uno de dos equipos con el mismo nombre, que un corte previo a la señal o una racha empezada antes cuente como acierto, que quede audio en memoria tras un error o que un resultado tardío avance la serie. Usa los dobles de `test_cortes.py` y `test_practica18a.py`.

En la [práctica 18A.2](docs/PRACTICA18A2.md) sigue `eco.measure` hasta `fit` y `evaluate`. Intenta que una muestra evaluada cambie el desfase o el ajuste, que un retardo ambiguo se dé por bueno, que una señal cercana al fondo cuente como mejora, que se oculte un empeoramiento, también el causado por realinear, o que quede audio tras cancelar o fallar, también en el búfer de Silero. Comprueba los dB con una reducción conocida y que la ventana de la 18A no cambie. Usa los dobles de `test_eco.py` y `test_practica18a2.py`.

En la [práctica 18A.3](docs/PRACTICA18A3.md) sigue `intervencion.measure` hasta `analyse`, `decide` y `outcome`. Intenta que el escenario o la señal cambien una decisión, que lo posterior a la alineación reajuste algo, que una decisión previa o ambigua cuente como acierto, que una toma no evaluable o una serie incompleta aprueben, que una señal tardía se acepte, que la ventana o el portapapeles revelen resultados antes de tiempo, que una entrada en ceros o congelada se acepte en cualquier toma, que una voz suave se rechace por ello o que quede audio tras cancelar o fallar. Comprueba que la 13B y la 18A.2 den lo mismo que antes de compartir piezas. Usa los dobles de `test_intervencion.py` y `test_practica18a3.py`.

En la [práctica 18A.4](docs/PRACTICA18A4.md) sigue `Detector.feed` hasta `_align`, `_echo` y `_frame`. Intenta que el audio futuro cambie algo ya emitido, que la hora de emisión no incluya la espera del filtro, que una pérdida repartida entre dos bloques pase, que se decida con menos de ocho tramas o con una puntuación no válida, que un fallo posterior borre una falsa activación, que la memoria crezca o que quede audio tras cerrar. Intenta también que una toma recortada, un detector parado o un tramo insuficiente cuenten como control correcto o como medición de ritmo, que la cola posterior a la frase invalide una toma y que pase un bloque de otro tamaño o una salida rara de Silero. Comprueba el residuo muestra a muestra contra la 18A.3. Usa los dobles de `test_incremental.py` y `test_practica18a4.py`.

En la [práctica 18A.5](docs/PRACTICA18A5.md) sigue `observacion.measure` hasta `play`, `Line` y `Route.attend`. Intenta que una detección o el fallo de una ruta calle a Serena o alcance a la otra, que se lea un bloque ya sobrescrito, que se decida con bloques posteriores a una pérdida, que un aviso solo salga al final, que una ruta sin terminar cuente como control correcto, que la copia parcial revele una detección o que quede audio tras cancelar o fallar. Prueba también un cierre fallido en las 14 tomas, con Esc y sin él, una salida en silencio y una señal tardía. Comprueba que cada ruta dé lo mismo que el detector de la 18A.4 con los mismos bloques. Usa los dobles de `test_observacion.py` y `test_practica18a5.py`.

En la [práctica 18B.1](docs/PRACTICA18B1.md) sigue `parada.measure` hasta `Cutter.decided`, `Cut` y `observacion.play` con `cut`. Intenta que se entregue voz después de la petición, que el corte espere a la ventana o a otra llamada del equipo, que una petición atrasada alcance a la toma siguiente, que un corte sin voz pendiente, con Esc o por avería cuente como útil, que un falso corte se descarte por faltar HABLA y que quede audio tras cortar. Prueba un equipo que muere antes de la petición, una pérdida entre la decisión y el corte, y un cierre fallido tras cortar. Comprueba que el balance no se vea ni se copie antes de la última respuesta, que un cierre sin confirmar en esa toma no oculte el diagnóstico y que la cabecera nunca contradiga el veredicto. Comprueba que responder qué se oyó no abra el audio ni cambie el resultado, y que la 18A.5 siga sin cortar. Usa los dobles de `test_parada.py` y `test_practica18b1.py`.

En la [práctica 18B.2](docs/PRACTICA18B2.md) sigue `frase.measure` hasta `Listener`, `Follower.sent` y `observacion.play` con `cut.stays`. Intenta que falte o se repita una muestra al decidir, que se reste voz de Serena que no se entregó, que el teclado alargue la frase, que una pausa corta la parta, que se transcriba sin cierre confirmado, con audio perdido o en el límite, y que una pérdida al cerrar estropee una frase completa. Atasca el detector tras la petición, para el audio y habla sin pausa: el micrófono debe empezar a cerrarse a los seis segundos de reloj, sin aceptar más bloques, y nada que llegue tarde puede transcribirse. Comprueba que un detector atascado no retrase el aviso de cierre, conserve su memoria hasta acabar y bloquee otra toma. Busca el texto en `Take`, el resumen, la copia y la ventana después de valorar, repetir, cancelar o cerrar. Prueba Esc antes, al decidir, durante la frase y mientras trabaja Small, donde no debe hablarse de un cierre pendiente. Comprueba que ningún balance aparezca antes de la última respuesta y que la 18A.5 y la 18B.1 no cambien. Usa los dobles de `test_frase.py` y `test_practica18b2.py`.

En la [práctica 18B.3](docs/PRACTICA18B3.md) sigue `Engine.trial` hasta `frase.listen`, `Review`, `Gate` y `interrupted`. Intenta que salga un texto sin confirmar, distinto del aprobado o dos veces: con doble clic, una tecla, un permiso anterior, un reintento del núcleo o una consulta abandonada. Cancela en cada fase, también justo después de confirmar y con la IA ocupada, y comprueba que nada llegue ni suene después. Busca un borrador descartado en la petición siguiente, y la conversación en `Trial`, el resumen, los registros y los mensajes de error. Comprueba que la petición lleve la lista de herramientas vacía, que el aviso no afirme qué se oyó y que lo pendiente de la primera lectura no suene. Prueba una respuesta que no se puede leer, unas bocinas que desaparecen antes de la segunda lectura y un cierre sin confirmar. En modo real nunca puede haber una tercera petición, y la primera también se confirma. Mira que el rótulo del micrófono diga la verdad en cada fase. Haz que la voz se detecte con una trama por entregar, justo en el límite y después: el aviso, la pantalla y el resumen deben distinguir corte y envío. Comprueba que un falso corte rechazado por Small siga contando como falso y no cambie el historial. Usa los dobles de `test_redireccion.py` y `test_practica18b3.py`, sin red ni saldo.

En la [práctica 17](docs/PRACTICA17.md) sigue `Continua.run` y `_block`. Comprueba que el seguimiento solo se abra tras una respuesta leída, con la salida cerrada y la cola esperada, y que nunca se envíe silencio, una toma dudosa, «Alfred» o «Alfredo». Prueba una voz a 5.8 s que siga después de 6 s, otra que empiece tarde, el teclado y el retardo del detector con `take(start=...)`. Revisa que despedidas y negaciones se distingan, que los límites no se prolonguen y que Esc sea definitivo en cada etapa. Usa los dobles de `test_continua.py` y `test_practica17.py`. En la ronda 2 intenta que un número de serie, un código tras quitar negritas o una cantidad como 5V se deletreen, que una referencia se reparta entre dos tramos o que la pantalla y el proveedor reciban la forma deletreada. En la ronda 3 declara un dato privado sin modelo, en minúsculas o con espacios, y comprueba que la preparación durante la espera de la IA se detenga al responder o cancelar.

En la [práctica 16B](docs/PRACTICA16B.md) sigue `Conversation.run` y `SesionHablada`. Comprueba que nada se envíe antes del permiso, que un «no» termine la sesión, que el modelo solo reciba consultas de lectura y que «Alfredo» no salude. Prueba Esc en cada etapa, también con la IA ocupada, y el cierre sin confirmar. Las frases rechazadas no deben mostrarse ni enviarse y el resumen no debe contener texto. Una voz de fondo no debe prolongar la sesión. En la lectura comprueba el orden, que solo haya un tramo adelantado, que Esc lo descarte y que el recorte no toque sonidos suaves. Intenta que `respuesta.spoken` diga algo distinto de lo que muestra la pantalla. Usa los dobles de `test_conversacion.py`, `test_respuesta.py` y `test_practica16b.py`.

En 16A comprueba que la vista de fallos sea opcional, que se borre al minimizar o cancelar y que el texto no pase a `Turn`, al portapapeles ni a la voz. El paso de la guía no debe sesgar la decisión sobre la frase reconocida. Simula un sonido breve seguido de una llamada tras una pausa. Los tiempos deben corresponder al primer tramo, sin márgenes ni silencio final. «¿Qué día era hoy?» debe consultar el reloj. Por decisión de la persona propietaria, «Alfredo» solo también saluda y, tras el saludo, «Laura» y «¿Qué día soy?» cuentan como la hora y la fecha. Comprueba que solo valgan como frase completa y que las prácticas 14 y 15 sigan rechazando «Alfredo». Prueba también «Voz suave» con golpes breves y señal débil sostenida. Verifica el mismo recorte si ambas aperturas coinciden y la exclusión de la calibración en las métricas.

En la [práctica 16A](docs/PRACTICA16A.md), simula dos entradas con un saludo intermedio. Comprueba la exclusión entre captura y reproducción, Esc durante el saludo, la salida sin confirmar y la segunda toma sin otra pulsación. Prueba negaciones, nombres parecidos, entradas truncadas y lecturas del reloj no válidas. Ninguna transcripción debe reproducirse, guardarse ni convertirse en una acción arbitraria. Revisa también que se mantenga el límite original de un minuto en la 15.

La revisión de `bfd451d` precede a las correcciones de la práctica 15. Para comprobarlas, simula ruido desde el segundo 10 hasta el final sin pausa. Espera un único tramo largo de 50 s. Al cancelar con Small ocupado, comprueba que se indique el cierre antes de terminar el cálculo y que una falta de confirmación durante dos segundos bloquee la reapertura.

En la [práctica 15](docs/PRACTICA15.md), simula una entrada de 60 s y un reconocimiento lento. Verifica el inicio manual, los dos límites de captura, la segunda llamada durante el cálculo y los descartes por saturación. Prueba Esc, minimizar, cierre tardío y fallo del controlador al cerrar. Comprueba que las métricas se atribuyan al inicio del tramo y que el resumen no incluya contenido privado. Mantén los dispositivos físicos desactivados en las pruebas.

En la [práctica 14](docs/PRACTICA14.md), comprueba «Alfredo», menciones, palabras dudosas, silencio, límite de captura y cancelación tardía. El indicador es el único efecto de una detección. Revisa que no se incluyan las transcripciones en el resumen y que el dictado de conversación conserve su configuración.

En la 13B comprueba que Silero se ejecuta después de cerrar el flujo, que el análisis solo usa ventanas completas hasta cada instante y que el audio se descarta. Verifica que las tres reglas comparten la toma y que la práctica 13 sigue cortando en vivo.

Para la [práctica 13](docs/PRACTICA13.md), revisa el flujo de audio en `voice/interrupcion.py`, la ventana y sus pruebas. Simula silencio, eco, golpes, voz simultánea, fallos del dispositivo y Esc. Comprueba que solo se abre un flujo por petición manual, que el micrófono nunca alimenta las bocinas y que una toma cancelada no aporta métricas.

Para la [práctica 12](docs/PRACTICA12.md), compara con la rama de la 11. Usa dobles de audio para comprobar el orden de reproducción, Esc durante la segunda síntesis, cierre, fallos de salida y reintentos. Revisa si la medición del hueco refleja sus límites. No actives dispositivos.

Para la [práctica 11](docs/PRACTICA11.md), revisa `test_latencia.py` y `test_practica11.py`. Comprueba que la espera excluye la duración de la reproducción, la primera carga se identifica aunque se descarte una toma y la transcripción no se envía, sintetiza ni copia. Usa reloj y audio simulados.

Para el cierre por pausa, la revisión inicial llegó a `b109811`. Prueba con señales sintéticas que se mantienen los tiempos de calibración (0.5 s y 1.5 s), que Esc o un error identifican el borrador previo y que solo se toleran pérdidas de muestras posteriores a la decisión de cierre. Comprueba también la liberación de la entrada al cerrar y la ausencia del dictado en los registros.

Lee [docs/VOZ.md](docs/VOZ.md). En una revisión de solo lectura compara con `origin/main`. Sigue F8 hasta el borrador y las dos rutas de despacho, después F9 y Esc. Examina permisos caducados, cambios de sesión, resultados tardíos y el límite entre texto local y proveedor. Se validaron los seis pasos manuales de la PR 2. La prueba de Bluetooth corresponde al prototipo. En mantenimiento comprueba el permiso de recuerdos de sesión, el estilo diferido y la privacidad del diagnóstico. No accedas a credenciales, dispositivos ni servicios para reproducirla. La suite de voz usa el entorno opcional y dobles de prueba.
