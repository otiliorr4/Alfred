# Arquitectura de Alfred · v0.3

Describe el código actual. [architecture_v0.1.md](architecture_v0.1.md) queda como referencia histórica.

## Idea central

El modelo propone. El núcleo valida, pide permiso, ejecuta y anota. La interfaz solo muestra y pregunta.

```text
 Consola (cli, terminal)          Ventana de voz (Tk)
            │                                ▲
            │ texto, cancelar                │ avisos y preguntas (interface)
            ▼                                │
 ┌─ Assistant ───────────────────────────────┴──────────┐
 │  consentimiento · recuerdos · permisos · continuidad │
 │  └─ AlfredAgent: historial, turno y límites          │
 └──────┬───────────────────┬───────────────────┬───────┘
        ▼                   ▼                   ▼
  Model (model)        Tool (tools)       Memory (memory)
  hoy OpenAI (llm)     hoy el equipo,     SQLite
                       luego dispositivos
```

| Módulo | Responsabilidad |
| --- | --- |
| `assistant.py` | Punto de entrada para cualquier interfaz. Decide qué puede salir del equipo y qué se guarda |
| `agent.py` | Un turno: contexto, ciclo de herramientas, tiempo, cancelación y registro de lo ocurrido |
| `interface.py` | Puerto que implementa cada interfaz: `notify`, `ask` y `guidance` |
| `model.py` | Contrato neutral con el proveedor. No importa ningún SDK |
| `llm.py` | Adaptador de OpenAI Responses |
| `planning.py` | Convierte una llamada o un plan en acciones validadas |
| `tools/` | Declaración (`base`), permisos, ejecución y catálogo del equipo (`registry`) |
| `memory.py` | Almacén local con versiones |
| `prompts.py` | Carácter, criterio y honestidad. El estilo solo cambia el tono |
| `cli.py`, `terminal.py` | Comandos y lectura segura del teclado. Nada del núcleo los importa |
| `config.py`, `logging_config.py`, `main.py` | Configuración, diagnóstico y arranque |

## Voz por tecla

La entrada es [src/voz.py](src/voz.py). El paquete [voice](src/alfred/voice/) reutiliza el núcleo. La consola se instala sin las dependencias de audio.

```text
F8 → capture → reconocer (Whisper) → borrador editable ← teclado
                                            ↓ botón explícito
                                  ventana → sesion
                                    ├─ atajos → Assistant.read o tools.execute
                                    └─ chat → Assistant.submit → modelo y herramientas
                                            ↓ respuesta en pantalla
                              lectura → serena → supertonic (M5) → salida
```

- Tk es el único dueño de la ventana. Un trabajador por operación envía eventos identificados por turno. La interfaz ignora los de operaciones anteriores y las respuestas canceladas. Tras 45 s de carga lenta de Whisper se permite escribir y se recoge el motor cuando llega. Una lectura tiene 120 s en total.
- La sesión usa SQLite en memoria. Crea el cliente al elegir chat y presenta los permisos en pantalla. Cada diálogo caduca con su propia solicitud. Las acciones de confirmación fuerte quedan denegadas. Los atajos de apertura conceden un permiso por intento.
- El parámetro opcional `stop` de `Assistant.submit` conserva la cancelación previa al envío. El hilo de consulta vuelve a comprobarla antes de invocar al proveedor.
- El chat nunca activa lectura automática. El botón local permite escuchar resultados reconocidos de hora, estado y disco si se habilita la casilla. F9 reproduce el último texto permitido, sin volver a consultar. La entrada y la salida se excluyen mutuamente.
- [Modelo y preparación](src/alfred/voice/modelo.py) separa las descargas explícitas de la inferencia local. El comparador de dictado es una herramienta de prueba que no interviene al conversar.
- La entrada elige un único Whisper al arrancar. Small emplea el ajuste Glosario de la práctica 09. Base conserva el dictado sin pistas. La selección explícita tiene prioridad. Sin selección explícita se usa Base si faltan archivos de Small y están presentes todos los de Base. La carga verifica el modelo escogido.
- [Glosario](src/alfred/voice/glosario.py) valida las pistas y sustituye el archivo local al guardar. Es una preferencia de la cuenta de Windows separada del historial y la memoria. Tk toma una copia del texto al pulsar F8 y la pasa a `recognize` como `hotwords`. No se añaden herramientas, correcciones de texto ni permisos. El borrador sí puede incluir términos sugeridos.

Las órdenes directas de memoria se reconocen con `memory_request` tanto en la ventana como en el núcleo. La ventana las deriva a `Assistant.submit` por el canal local, sin preparar el proveedor. La autorización para compartir el dato es independiente de la autorización de envío del chat. El agente aplica el estilo al preparar el primer envío sin perder las instrucciones de la interfaz.

### Cierre de la entrada

Al pulsar F8, Tk toma el valor de la casilla de grabación fija y las pistas de dictado. El trabajador de `reconocer.take` usa `final_frase.capture_auto` con el mismo segundo de pausa de la validación o la captura fija anterior. Ambas cierran la entrada antes de inferir. Ni la falta de actividad ni la cancelación abren otra toma. El resultado distingue la duración del recorte, la escucha y el cálculo. El diagnóstico de niveles de las prácticas queda fuera del borrador y de los registros.

La señal para hablar depende de la calibración del modo activo. La captura automática acepta el prefijo de audio si el detector confirma la pausa sin pérdidas de muestras. Las pérdidas posteriores durante el cierre del flujo quedan fuera de ese prefijo. La cancelación sigue descartando el resultado. Si queda texto de la toma anterior, la interfaz lo señala al cancelar o fallar.

## Medición de dictado

`src/practica08.py` reutiliza la captura y el reconocimiento sin crear una sesión de Alfred. `voice/medicion.py` evalúa por turnos ambos modelos sobre los mismos recortes en memoria. Una toma válida que no genera texto cuenta como omisión. Una falla de captura admite repetir la toma. Los resultados agregados solo se copian por decisión de la persona.

`src/practica09.py` especializa esa ventana. `voice/ajustes.py` carga Small una vez por bloque con actividad y rota tres configuraciones sobre cada toma. Los controles sin voz admiten `NoActivity` como resultado filtrado. Una señal nula sigue siendo un error. El glosario y el ancho de búsqueda se pasan por llamada, sin estado global que afecte al dictado normal.

`src/practica10.py` abre una ventana independiente. `voice/final_frase.py` observa el prefijo ya recibido por `capture._record` fuera del callback de audio. Evalúa tramas de 20 ms antes de recortar. El cierre por pausa se solicita solo tras actividad. En ausencia de observador se conserva la captura fija. El trabajador de `voice/ensayo.py` espera a que se cierre la entrada antes de transcribir. Tk descarta resultados cancelados, recoge la valoración y permite copiar las métricas sin texto. Véase [Práctica 10](docs/PRACTICA10.md).

`src/practica10b.py` comparte la ventana de la 10, pero graba seis segundos fijos. `capture_margins` recorre las tramas una vez y guarda la primera decisión de cada margen. La referencia usa la última actividad disponible. Los recortes con los mismos bordes comparten un único array. `voice/pausas.py` reutiliza su transcripción únicamente dentro de esa toma. La actividad posterior se calcula a partir de la señal, independientemente del texto.

La opción `--validar` de la práctica 10 cambia solo el intervalo de cierre a un segundo y la lista de frases. El detector agrega métricas de nivel y duración del inicio. Una toma sin actividad no pasa a Small. La comparación 10B y el arranque normal de la práctica 10 mantienen sus parámetros.

`src/practica11.py` reutiliza los controles y el trabajador de la 10. `voice/latencia.py` cronometra desde la última trama activa observada hasta el aviso de arranque de `serena.reproducir`. Usa Small y una única instancia del motor de síntesis por ventana. El índice de la toma elige una respuesta fija. El dictado solo se muestra en la ventana. No intervienen el proveedor, el despachador ni las herramientas. Véase [Práctica 11](docs/PRACTICA11.md).

`src/practica12.py` mantiene una sola prueba activa. En [la comparación por oraciones](docs/PRACTICA12.md), `voice/continuidad.py` inicia la segunda síntesis al recibir el aviso de arranque de la primera salida. El hilo auxiliar solo sintetiza. El trabajador de la prueba reproduce en orden y espera al auxiliar antes de admitir un nuevo intento. Ambos consultan la misma señal de cancelación. La ventana principal sigue usando la lectura habitual.

## Interrupción experimental

En la [práctica 13](docs/PRACTICA13.md), `src/practica13.py` sintetiza el guion una vez y solo solicita audio al pulsar F8 o Iniciar. `voice/interrupcion.py` abre un flujo dúplex por toma con una frecuencia común. En cada bloque de 20 ms calcula el nivel del micrófono y entrega a la salida únicamente el guion. El detector mantiene niveles de fondo y una ventana de ocho tramas. La primera toma estima la referencia. En las demás, un nivel sostenido suficiente aborta la salida. El trabajador cierra el flujo antes de publicar el resultado. Esc descarta el intento, incluso si ya había un resultado en la cola. La ventana de conversación no usa este detector.

La 13B reutiliza ese flujo sin cortarlo por nivel. `voice/interrupcion.py` reserva un búfer por toma y anota cuándo se cumple la regla original y cuándo hay ocho tramas consecutivas. Con el flujo cerrado, `voice/filtro_voz.py` evalúa la señal con el modelo local de Silero. Para cada candidato usa solo las ventanas de voz ya completas en ese punto. El búfer de entrada se limpia al salir. La ventana recibe métricas sin audio. En la 13 original no se reserva ese búfer ni se carga el modelo VAD.

## Llamada por nombre

En la [práctica 14](docs/PRACTICA14.md), `src/practica14.py` reutiliza el trabajador, la cancelación y los controles de la 10. `voice/llamada.py` usa una toma por F8 y Small sin pistas. Se descartan tomas al límite y sin actividad. El modo opcional `require_all` de `reconocer.recognize` evita aceptar un nombre aislado tras eliminar palabras dudosas. El detector desconoce el resultado esperado. Solo devuelve una categoría y tiempos. La interfaz contrasta esa categoría con el guion y muestra un indicador. No hay ruta al despachador ni escucha continua.

En la [práctica 15](docs/PRACTICA15.md), `src/practica15.py` inicia una sesión por petición manual. `voice/escucha.py` mantiene un flujo de entrada y limita la captura por reloj monotónico y por número de muestras. El callback entrega tramas de 20 ms a una cola de hasta un segundo. Una pérdida invalida la sesión. El segmentador calibra el fondo durante un segundo, abre tras 80 ms por encima del umbral y cierra con un segundo de pausa. Descarta el tramo completo si el búfer supera seis segundos y espera una pausa antes de admitir otro.

`voice/manos_libres.py` separa el consumo de audio del cálculo de Small. Admite hasta dos trabajos pendientes con un solo trabajador, contabiliza los excesos y descarta el tramo final incompleto. Comparte `llamada.identify` con la 14. La ventana recibe solo métricas y categorías. Cada evento se asocia a una sesión para descartar respuestas tardías. La cancelación alcanza la captura, la cola y la publicación de resultados. Un error de cierre bloquea el reinicio. La práctica no importa el despachador.

Durante la práctica 15, la fuente informa del cierre al salir, antes de esperar al trabajador de Small. Tk mantiene la ventana al solicitar la salida hasta recibir confirmación. Si hay un error o vence el margen de dos segundos tras cancelar, muestra un aviso y bloquea nuevos intentos. El segmentador contabiliza el tramo perdido desde que supera la capacidad, incluso si termina el minuto sin otra pausa. Mide su duración desde la primera trama activa.

La [práctica 16A](docs/PRACTICA16A.md) usa `src/practica16a.py` y `voice/dialogo.py`. Un trabajador por intento alterna entrada, reconocimiento, salida y una posible segunda entrada. `escucha.listen(single=True)` cierra tras una frase o a los ocho segundos y reutiliza el mismo ciclo de cierre de la 15. La segunda escucha hereda el umbral de la primera y solo comienza tras un saludo reproducido y un margen de 250 ms. Cancelar invalida los resultados de ambas fases.

Serena prepara el saludo en memoria al cargar. Solo se sintetizan frases fijas o texto de `lectura.hora` tras validar la respuesta del reloj. El nombre aislado habilita una pregunta. Solo la 16A acepta también «Alfredo» y dos confusiones de Small en la pregunta. `llamada.classify` no cambia. Una lista cerrada de frases permite consultar únicamente `obtener_fecha_hora` con argumentos vacíos y permiso automático mediante `tools.execute`. El guion de la ventana nunca se pasa al reconocedor. La prueba no usa la interfaz de chat.

La guía de 16A evalúa el resultado después del intento. Nunca sugiere la respuesta al modelo. Al solicitar expresamente el diagnóstico, un callback entrega el fragmento rechazado a una etiqueta temporal de Tk. Se descarta si hubo cancelación. El tipo `Turn` solo conserva categorías, niveles agregados y tiempos. Las preguntas se validan por frase completa, con variantes de cortesía y una lista cerrada de consultas. `Segmenter` calcula el inicio y la duración del tramo por tramas de 20 ms. Si se rechaza, `Turn.rejected` conserva solo los dos tiempos relativos a la escucha correspondiente. Las latencias hasta la salida siguen usando el reloj monotónico. En la 16A, `voice/silero.py` clasifica cada trama durante la captura y `Segmenter` trata como silencio las que no contienen voz. Para abrir suma las tramas fuertes de una misma voz en 400 ms, sin exigir que sean seguidas. Cada escucha crea su propio estado. El recorte conserva la espera de cierre completa y `Dialogue` rechaza como llamada un tramo de más de 1.2 s. La práctica 15 no lo usa. La opción de 16A «Voz suave» añade una apertura paralela de seis tramas a 3 dB por debajo del umbral normal, con el mismo mínimo absoluto y sin cambiar el cierre. Los contadores incluyen el segundo de calibración, que se analiza al conocer el umbral.

La [práctica 16B](docs/PRACTICA16B.md) usa `src/practica16b.py` y `voice/conversacion.py`. `Conversation` repite en un solo trabajador la espera del nombre, el saludo, la pregunta, la consulta y la lectura, con `dialogo.take` para cada escucha. `SesionHablada` hereda de `Sesion`. Limita el catálogo a herramientas `AUTOMATIC` y crea el `Assistant` con `offers=False`, de modo que el modelo no ve aperturas ni `proponer_recuerdo`. La pregunta entra por `Assistant.submit`, que conserva el consentimiento, la cancelación y la personalidad. Iniciar la sesión y aceptar ese consentimiento sustituyen al borrador de la ventana principal. `Exchange` solo contiene categorías y tiempos. `voice/respuesta.py` crea la copia hablada, la pasa por los filtros de `lectura.chat` y devuelve tramos completos o un motivo. `_speak` reproduce en un solo hilo y sintetiza como máximo un tramo por adelantado en otro. `serena.recortar` reduce solo el silencio exterior.

La [práctica 17](docs/PRACTICA17.md) usa `src/practica17.py`, que hereda la ventana de la 16B, y `voice/continua.py`. `Continua` hereda de `Conversation` y reutiliza `_turn`, `_transcribe`, `_send` y `_speak`. Tras una respuesta leída, `_block` espera la cola y abre una escucha con `take(start=FOLLOW)`: la voz debe empezar en ese plazo, pero la frase termina con los límites de la pregunta. Reutiliza el umbral de la llamada para no recalibrar. Un bloque admite `FOLLOWUPS` continuaciones y emite un `Block` con su motivo de cierre. La ventana fija `Continua.follow` antes de cada sesión y `run` lo consume. `SesionContinua` solo añade una indicación al modelo. `Simulado` sustituye al proveedor en el modo de prueba. `Continua.codes` hace que `respuesta.spoken` marque las referencias técnicas antes de adaptar unidades, solo en la copia hablada; `Conversation` lo deja desactivado. `Continua._synth` sustituye la síntesis de un tramo marcado: la prosa se sintetiza aparte y cada referencia se monta con nombres de letras y cifras guardados por ventana, unidos por silencios fijos.

La [práctica 18A](docs/PRACTICA18A.md) usa `src/practica18a.py` y `voice/cortes.py`. `cortes.Detector` hereda del detector de la 13 y añade la persistencia sobre las mismas tramas. `cortes.measure` reutiliza el flujo dúplex de `interrupcion._stream` con `complete=True`, que termina la frase aunque haya detección, y con los equipos elegidos. Los guarda como `Port`, por nombre, y los localiza de nuevo tras recargar PortAudio, porque su número cambia al desconectar uno. Un nombre repetido en el mismo sistema de audio no se abre. Un solo hilo de la ventana hace todas las llamadas de audio. El tipo de toma y la señal solo llegan a `score` y `summary`, con las decisiones ya tomadas. Allí `began` distingue el inicio de la racha de la hora en que decide la persistencia. No importa el núcleo ni el reconocedor.

La [práctica 18A.2](docs/PRACTICA18A2.md) usa `src/practica18a2.py`, que hereda la ventana de la 18A, y `voice/eco.py`. `eco.measure` entrega a `interrupcion._stream` la frase con silencio alrededor y recoge el micrófono en un búfer de RAM que se borra al salir. `fit` produce un `Model` con la respuesta de la sala, el retardo y el ritmo. `evaluate` lo aplica sin cambiarlo y separa el tramo que estima el desfase del que se puntúa. Solo `Model` y las métricas pasan de una toma a otra. Silero es opcional.

La [práctica 18A.3](docs/PRACTICA18A3.md) usa `src/practica18a3.py`, que hereda la ventana de la 18A.2, y `voice/intervencion.py`. `eco.capture` graba la toma y borra el audio al salir. `intervencion.Clock` cuenta tramas y avisa a la pantalla, y `Marks` guarda cuándo se pintó cada señal. Antes de analizar, `lost` busca muestras idénticas seguidas en la entrada sin convertir y descarta la toma si se perdió la señal. `analyse` resta el eco con el modelo congelado y llama a `decide` una vez por entrada, solo con señal y parámetros. El nivel es el de la 13 y la combinación con Silero, `filtro_voz.first`, la de la 13B. El escenario y las señales solo llegan a `outcome`, con las decisiones ya tomadas.

La [práctica 18A.4](docs/PRACTICA18A4.md) usa `src/practica18a4.py`, sin ventana, y `voice/incremental.py`. `incremental.Detector.feed` recibe el bloque captado y el entregado a la salida, y devuelve la primera decisión cuando ya puede emitirse. Con `stop`, el final de la frase, acaba en `FINISHED` o en uno de los estados de `FAILED`. El banco solo da por medida una toma en `FINISHED`. `Resampler`, `High`, `Tail`, `Loss` y `Silero` guardan solo la historia que necesita el bloque siguiente. El modelo acústico, la búsqueda del desfase y el umbral son los de `eco.py` e `intervencion.py`. El banco fabrica las tomas, conoce el escenario y puntúa después. Solo la 18A.5 usa el detector en vivo.

La [práctica 18A.5](docs/PRACTICA18A5.md) usa `src/practica18a5.py`, que hereda la ventana de la 18A.3, y `voice/observacion.py`. `eco.located` localiza los equipos y prepara la salida, también para `eco.capture`. En `play`, la función de audio entrega la frase y copia el micrófono en `Line`, una cola circular de un segundo que nunca espera. Dos `Route` la leen, cada una en su hilo y con su `incremental.Detector`. `Watched` añade a ese detector dos números por trama para estimar el nivel del eco. Ninguna ruta puede detener la salida. Los avisos llegan a la ventana por la cola de eventos de siempre, y `Marks` anota cuándo se pintó cada uno. El escenario y las señales solo llegan a `outcome`, que clasifica con `intervencion.classify`. Las dos tomas de preparación son las de la 18A.3, con `confirm=True` para exigir que el sistema confirme el cierre. Sin él, `interrupcion._stream` cierra como siempre.

La [práctica 18B.1](docs/PRACTICA18B1.md) usa `src/practica18b1.py`, que hereda la ventana de la 18A.5, y `voice/parada.py`. `Cutter` es una `Route` que termina con la primera detección y llama a `Cut.request`. `Cut.wake` despierta a `observacion.play`, que cierra el flujo y descarta la cola del equipo. La función de audio atiende la misma petición con `Cut.attend`. `Cut.finish` marca un flujo ya terminado, y desde ahí una petición no hace nada. `parada.Take` separa la detección (`heard`) de lo que consiguió (`stop`). Lo que oyó la persona vive en la ventana y solo llega al resumen. Sin `cut`, `play` entrega la frase entera, como en la 18A.5.

La [práctica 18B.2](docs/PRACTICA18B2.md) usa `src/practica18b2.py`, que hereda la ventana de la 18B.1, y `voice/frase.py`. Con `Cut.stays`, `play` entrega silencio tras el corte y sigue captando hasta que alguien active `Cut.wake`. `Follower` mantiene el detector en marcha y `Follower.sent` le da como referencia lo entregado de verdad. `Listener` guarda el residuo en una sola memoria: antes de decidir conserva los últimos 0.8 s y después crece hasta el final de la frase, que marca Silero. `Cut.left` da el plazo por reloj desde la petición: lo consultan `play`, que empieza a cerrar, y la función de audio, que deja de aceptar bloques. `Cut.expired` impide usar una captura vencida. `_talk` espera al detector un máximo de `WAIT`, y `Follower.leave` deja que borre el audio quien acabe el último. `measure` devuelve la toma y, por separado, el texto de `reconocer.recognize`. `Take` y el resumen nunca lo contienen. Las valoraciones viven en la ventana.

La [práctica 18B.3](docs/PRACTICA18B3.md) usa `src/practica18b3.py`, que hereda la ventana de la 18B.2, y `voice/redireccion.py`. `Engine.trial` recorre un ensayo en el hilo del audio: pregunta, lectura con `frase.listen`, decisión, redirección y segunda lectura. `Reader` es la lectura de la 17. `whole` prepara la respuesta completa antes de abrir el micrófono. `Review` lleva un texto a la ventana y espera una decisión que vale una vez. `SesionDirigida` es la `Sesion` de siempre sin herramientas, y `Gate` se interpone entre `Assistant` y el proveedor: exige una aprobación para el texto exacto, la gasta y no deja que el núcleo reintente. `interrupted` rehace el turno inicial con un registro de lo entregado a la salida, que el modelo recibe con el rol de la aplicación. Si ya no quedaba voz que cortar (`Take.cut`), el registro dice que se entregó entera. `met` exige a una interrupción el corte (`cut`) y el final pedido (`settled`). `Trial` y el resumen no contienen textos. La conversación llega a la ventana en `Said`.

La [práctica 18B.4](docs/PRACTICA18B4.md) usa `src/practica18b4.py`, que hereda la ventana de la 18B.3, y `voice/charla.py`. `Charla` lleva los turnos de una conversación en el hilo del audio y no capta ni autoriza: `_question` y `_follow` usan las escuchas de `Continua`, `_listen` usa `frase.listen` y `_settle` espera un `Review` o, en simulación y sin interrupción, deja pasar el texto. `_send` sustituye el último turno por el de `interrupted` antes de una redirección, así que el historial de `AlfredAgent` es el único hilo. `run` lo vacía al empezar y al acabar, y entonces pide a `Double` lo que recibió con `forget`. Cada consulta anota en la lista de su conversación, y una abandonada escribe en una que ya nadie mira. `Reader.hear` busca el micrófono elegido por su nombre en cada apertura y se lo pasa a `escucha.listen` con `device`. Las fases de las dos familias llegan a la ventana por el mismo aviso: `emit` traduce las de la 17 y `Cue` lleva las señales de las escuchas breves. `Step` y `Talk` guardan categorías y tiempos, nunca textos. El presupuesto de `Gate` es de la ventana, no de la conversación. `frase.Near` resume el nivel y la actividad de Silero al decidir y solo lo lee el resumen.

## Recorrido de un turno

1. La interfaz llama a `Assistant.submit(texto)`. «Recuerda que …» sin pregunta se guarda aquí mismo, sin enviarlo.
2. Se comprueba el permiso para conversar y se resuelven los recuerdos sin decidir.
3. `AlfredAgent.run` compone la petición: instrucciones y herramientas, recuerdos autorizados, historial, fecha y mensaje. Lo estable va primero porque OpenAI abarata los prefijos repetidos.
4. El modelo responde o pide una herramienta. La petición se espera en otro hilo: en Windows una lectura de red bloqueada no atiende Ctrl+C hasta que termina ([python#41437](https://bugs.python.org/issue41437)), y la ventana también puede interrumpir.
5. `decompose` valida la llamada completa. Si algo es inválido no se ejecuta nada y el modelo recibe el motivo para corregirse.
6. `tools.execute` es el único punto que ejecuta. Consulta el permiso, llama a Python y devuelve evidencia escrita por la aplicación.
7. El resultado vuelve al modelo, que continúa o responde. El turno se guarda también si falla o se cancela a medias.

Cada `Turn` conserva el mensaje, la respuesta y un **registro** de acciones, rechazos y fallos. En el turno siguiente ese registro viaja con rol de aplicación, así que «¿por qué no se abrió?» o «continúa» tienen respuesta.

## Cancelar

Cancelar debe ser definitivo, sobre todo por voz: la persona habla mientras Alfred trabaja o espera una respuesta.

- **Cada turno lleva su propia señal.** `cancel()` invalida el turno en curso y los que esperan. Una señal invalidada no vuelve a ser válida, aunque empiece otro turno. Lo que se envíe después no se ve afectado.
- **Una respuesta tardía no decide nada.** Si se cancela con una pregunta abierta, un «sí» posterior no ejecuta la acción, no concede permisos y no guarda ni comparte recuerdos.
- **Se comprueba justo antes de cada efecto**, también tras el permiso. El registro distingue lo que no llegó a ejecutarse de lo que se interrumpió con resultado desconocido.
- **Una petición abandonada no genera otra.** El adaptador envía una sola por llamada. El reintento lo decide el hilo del turno, que ya no existe si se canceló, se pulsó Ctrl+C o se agotó el plazo.
- **También cancelan** `revoke()`, `new_conversation()` y retirar un recuerdo compartido: un turno en marcha seguiría usando lo que se acaba de retirar.

Lo que cancelar no puede hacer: retirar la petición que ya salió, que además se cobra; detener una herramienta que está trabajando; ni interrumpir `Interface.ask`, que debe cerrar la propia interfaz.

## Límites

| Recurso | Política |
| --- | --- |
| Mensaje | 16 000 caracteres |
| Historial | 20 turnos y 32 000 caracteres. El último nunca se descarta: si es enorme, se recorta por el centro |
| Recuerdos | 400 caracteres cada uno. Acompañan todos los autorizados mientras sumen menos de 4 000; si no caben, primero los relacionados con la consulta y después los recientes |
| Acciones | 8 por turno. Un efecto no se repite en el mismo turno, ni siquiera tras fallar; las consultas sí |
| Salida | 8 000 tokens, razonamiento incluido, y 25 000 con `high` o más. Si se agota, se entrega el texto parcial con un aviso |
| Tiempo | 120 s por petición y 300 s por turno, sin contar lo que tarda la persona. Un permiso caduca a los 5 minutos |
| Reintentos | Uno, solo al consultar al modelo tras un corte o un error del servidor, y si el turno sigue vigente. Las acciones nunca se reintentan solas |
| Registros | 256 000 bytes y dos copias. Sin textos, argumentos ni mensajes de excepciones |

## Permisos y confianza

| `Permission` | Para qué | Comportamiento |
| --- | --- | --- |
| `AUTOMATIC` | Consultas inocuas | Las cubre el permiso para conversar. Siempre dejan evidencia visible |
| `OFFER` | Propuestas de Alfred, como guardar un recuerdo | Pregunta cada vez, una por turno. Un «no» es una respuesta normal |
| `SESSION` | Efectos reversibles, como abrir un programa | Pregunta. Puede concederse por destino hasta la próxima conversación |
| `ALWAYS` | Efectos irreversibles, físicos o delicados | Pregunta siempre con `strong=True`. No se puede conceder por adelantado |

- Una política desconocida se bloquea. Callar, cerrar, tardar o contestar otra cosa equivale a no.
- Un «no» a un efecto retira las herramientas el resto del turno: el modelo solo puede contestar.
- Los recuerdos viajan con rol de usuario y como JSON. No adquieren la autoridad de la aplicación ni forman parte de las instrucciones.
- El registro sí tiene esa autoridad. Por eso `label` y `evidence` solo pueden contener texto de la aplicación: **no incluyas en ellos contenido externo** (nombres de archivo, páginas, mensajes de un dispositivo).
- La consola vacía el teclado antes de preguntar y rechaza respuestas de varias líneas: un texto pegado no puede autorizar nada.

## Memoria

`memory.py` guarda recuerdos, pendientes y algunos ajustes. Cada recuerdo está **autorizado**, **privado** o **sin decidir**; solo los autorizados salen del equipo. La decisión se toma una vez y se puede cambiar.

Enviar todos los autorizados, en lugar de buscar los parecidos, evita el fallo principal de la v0.2: una pregunta sobre amoxicilina no encontraba «soy alérgico a la penicilina». Cuesta unos cientos de tokens y no necesita embeddings. A cambio, un recuerdo autorizado acompaña también a temas ajenos, y la aplicación lo dice al pedir permiso.

El modelo puede proponer un recuerdo o sustituir uno que ya ve. No puede leer, cambiar ni borrar los privados. Si propone uno que ya existe en privado, solo la persona lo sabe: si contesta que no, el modelo recibe lo mismo que si no existiera. Los identificadores sí son correlativos, así que un hueco revela que hay otra entrada, nunca cuál.

La base lleva número de versión (`PRAGMA user_version`). Para cambiar el esquema añade un grupo a `_MIGRATIONS`; no edites los publicados. La migración es una transacción y no deja copias, que conservarían datos borrados. La v0.2 todavía puede abrir una base de la v0.2.1.

## Conectar otra interfaz

Basta implementar el puerto. [tests/test_interfaces.py](tests/test_interfaces.py) contiene una interfaz hablada y un actuador simulados que sirven de contrato.

```python
class Voz:
    guidance = "Tus respuestas se escucharán: frases breves, sin código ni símbolos."

    def notify(self, notice): ...  # Decir, mostrar o ignorar según notice.kind

    def ask(self, question): ...   # Una clave de question.options, "" si dijo que no, None si no hubo respuesta

alfred = Assistant(memory, model, Voz())
alfred.resume()                    # Recupera la conversación si la persona lo activó
respuesta = alfred.submit(texto)   # Bloquea: llámalo desde un hilo de trabajo
alfred.cancel()                    # Desde otro hilo, si la persona interrumpe. Cierra también tu `ask`
```

- `submit` atiende un turno a la vez. `notify` y `ask` se llaman desde su mismo hilo: no llames a `submit` desde ellos.
- Ante `question.strong`, una interfaz que no identifique a quien habla debe devolver `None` y pedir la confirmación por otro medio.
- Los comandos de la consola son métodos de `Assistant` y de `Memory`. No hace falta imitar la sintaxis `/comando`.
- `share(id, True)` y `set_continuity(True)` amplían lo que sale del equipo o se conserva, sin preguntar: la interfaz responde de que los pide una persona presente. La consola los rechaza si su entrada está redirigida.

Queda por resolver en esa etapa, porque depende de cómo se use: entregar la respuesta por partes para empezar a hablar antes, anotar hasta dónde se escuchó una respuesta interrumpida y reconocer quién habla.

## Añadir una herramienta o un dispositivo

Declara un `Tool` y pásalo en `tools=`. El esquema, la validación, la pregunta y la evidencia salen de la declaración.

```python
Tool(
    "mover_servo", "Mueve el servo del soporte.", mover, Permission.ALWAYS,
    label=lambda angulo: f"Mover el servo a {angulo}°",
    evidence=lambda datos: f"El controlador confirmó {datos['angulo']}°.",
    params=(Param("angulo", int, "Grados", low=0, high=180),),
)
```

- Los valores fuera de rango se rechazan antes de preguntar; nunca se ajustan.
- Lanza `ToolError("…")` para los fallos previstos: la persona y el modelo verán ese texto.
- Una herramienta bloquea el turno mientras trabaja. Dale su propio tiempo límite y un estado seguro si se pierde la comunicación: cancelar el turno no detiene un motor.
- `ejecutar_plan` solo agrupa consultas y acciones con un destino enumerado. Las demás se encadenan llamada a llamada.
- Un sensor que avise por su cuenta necesitará un canal de eventos que hoy no existe.
