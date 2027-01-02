# Historial de cambios

## Práctica 18B.4 · Una conversación con interrupciones

- Nueva ventana. Una llamada, una pregunta y hasta dos continuaciones, por interrupción o por seguimiento y en cualquier orden. El tercer mensaje conserva los turnos anteriores y el aviso del corte.
- Une la llamada y el seguimiento de la 17, la escucha durante la lectura de la 18B.2 y la compuerta de la 18B.3. No hay captura, detector ni umbrales nuevos.
- Arranca en simulación. Una interrupción espera siempre un clic. El modo real se elige con `--real`, confirma todos los textos y admite tres consultas por ventana, contando las fallidas.
- Un único hilo abre cada flujo después de confirmar el cierre del anterior. La última respuesta se lee con el micrófono cerrado.
- Un descarte, una duda, una decisión caducada o un fallo terminan la conversación. Nada de lo dicho se reutiliza.
- Una frase empezada antes de «Puedes seguir» no se envía, porque pudo perder el principio.
- La ventana dice qué contexto viaja con cada texto antes de confirmarlo.
- «Yo no hablé» añade al resumen el nivel y la actividad de Silero al decidir. Es diagnóstico y no cambia la detección.
- La escucha breve admite un micrófono elegido. Sin él usa el predeterminado, como antes. La ventana y el resumen de la 18B.3 separan en métodos lo que la nueva cambia y se comportan igual.
- El límite de cinco minutos se mira también justo antes de abrir la pregunta. Un nombre reconocido al final podía abrirla fuera de plazo.
- Un sonido que no acaba a tiempo en el seguimiento termina por «continuación incompleta». Ya no pasa por silencio ni aprueba el control.
- El proveedor de prueba suelta lo que recibió al acabar cada conversación, también si se cancela durante la consulta.
- Tras una interrupción, la ventana aconseja dejar terminar la segunda lectura. Otra interrupción sigue valiendo, y el resumen dice qué quedó sin probar.
- Los textos rechazados con «Yo no hablé» se cuentan aparte de los descartados.
- Probada con dobles y en simulación a ritmo real. La primera serie con micrófono, bocinas y el proveedor simulado completó tres turnos con dos interrupciones y tuvo un corte sin hablar en el control. La segunda cumplió la conversación, con interrupción y seguimiento, y el control.
- Aparte, una conversación real con OpenAI cumplió la consigna: tres textos confirmados y tres consultas respondidas. La persona confirmó que se mantuvo el contexto y notó que una palabra mal transcrita perjudicó dos respuestas. Es un solo caso.
- Quedan para después la transcripción de términos técnicos, el tiempo hasta que empieza la voz y el diagnóstico de las respuestas que quedan solo en pantalla.
- La 18B.3 se integró en la PR 23.

## Práctica 18B.3 · Cambiar de rumbo mientras Serena habla

- Nueva ventana. Se interrumpe a Serena con otra pregunta, se revisa el texto y, solo al confirmarlo, Alfred responde a lo nuevo con el contexto del ensayo. Una pregunta y una redirección por ensayo. La explicación anterior no vuelve a sonar.
- Arranca en simulación, con un proveedor de prueba que cuenta qué mensajes recibió. El modo real se elige con `--real`, confirma cada consulta y admite dos por ventana.
- Una compuerta entre el núcleo y el proveedor deja pasar el texto aprobado una sola vez, sin herramientas ni reintentos.
- El contexto distingue lo que se entregó a las bocinas de lo que se oyó, que no consta. Un borrador descartado no entra en él.
- El micrófono se abre solo durante la primera lectura. La captura es la de la 18B.2, que ahora admite cualquier audio de Serena y se comporta igual. La reproducción de Serena admite una salida elegida. Sin ella usa la predeterminada, como antes.
- «Yo no hablé» anota un corte espontáneo sin guardar lo que se transcribió.
- Si la voz se detecta cuando ya no quedaba lectura por entregar, el contexto y la pantalla ya no hablan de interrupción. El resumen separa el corte del envío, y una interrupción solo cumple con los dos.
- Un falso corte figura como tal aunque el texto se rechace o se descarte.
- En la serie física con el proveedor simulado cumplieron 2 de 3 ensayos. Hubo un falso corte sin hablar, sin envío y con la causa abierta. En simulación, un ruido breve corta si coincide con Silero activo por el eco residual. No se cambiaron umbrales.
- Aparte, un ensayo real con OpenAI cumplió: dos peticiones sin herramientas, las dos respondidas, y la respuesta nueva en contexto. Es un solo caso, no resuelve el falso corte y la confirmación se mantiene.
- La guía de la 18B.2 ya no saca conclusiones del margen de Silero: por sí solo no permite determinar si faltaron palabras ni por qué. La 18B.2 se integró en la PR 22.

## Práctica 18B.2 · Escuchar la interrupción completa

- Nueva ventana con diez tomas: dos de preparación, dos controles, cuatro frases, una de ellas con negación, y dos exploratorias. Al detectar una voz Serena se calla y el micrófono sigue abierto hasta que la persona termina. Aislada de la conversación.
- Un solo flujo reproduce y capta. Tras el corte se entrega silencio, así que la cola del equipo termina de sonar. A cambio no se pierde ninguna muestra de la voz.
- Conserva 0.8 s anteriores a la decisión en la misma memoria que la continuación, sin empalme. La resta del eco usa lo que de verdad se entregó.
- La frase acaba tras un segundo sin voz según Silero, o a los seis segundos. Con el cierre confirmado, Small la transcribe en el equipo, sin pistas ni correcciones. Lo dudoso o incompleto se rechaza.
- La persona valora el corte, la primera palabra, el sentido, el final y si se coló Serena. El resumen separa corte, captura, transcripción y valoración, y nunca contiene la frase.
- Las piezas compartidas de la 18A.5 y la 18B.1 se comportan igual. La 18B.1 se integró en la PR 21.
- Ronda 2: los seis segundos corren también por reloj desde la petición de silencio. Antes solo los contaba el detector, y si se atascaba el micrófono seguía abierto hasta el plazo general de la toma. Una captura vencida ya no puede transcribirse. La espera al detector tras el cierre está acotada, y uno atascado bloquea otra toma. La pantalla separa empezar a cerrar de cerrado.
- Probada con dobles y en simulación a 44.1 y 48 kHz.
- Dos series físicas. En la primera se notaron cortes sin haber hablado y faltaron señales, sin causa conocida. La segunda, en un ambiente más controlado, cumplió el objetivo: 4/4 frases completas y 0/2 falsos cortes, con los seis cortes limpios.
- Cierre, solo en el resumen: el dato de Silero ya no se llama «primera voz». Dice si la actividad empezó dentro del audio conservado, antes o sin saberse, y no la presenta como voz perdida. No cambian los valores, el audio ni la puntuación.

## Práctica 18B.1 · Serena se calla cuando le hablas

- Nueva ventana con diez tomas: dos de preparación, seis principales y dos con voz casi al empezar. El detector de 300 ms de la 18A.5 calla de verdad a Serena, una vez por toma. Aislada de la conversación.
- El detector despierta al hilo de audio sin pasar por la ventana. La función de audio deja de entregar voz y el flujo se cierra enseguida, porque solo así se descarta lo que el equipo tenía en cola. Puede oírse un chasquido.
- Distingue corte útil, falso, ambiguo y sin efecto, fin natural, cancelación y avería. Un corte antes de HABLA no exige la señal que faltaba.
- Tras cada toma, con el micrófono cerrado, la persona dice qué oyó. Se guarda aparte de lo registrado.
- La 18A.5 comparte la reproducción y la ruta, y sigue sin cortar. Se integró en la PR 20 y completó su serie física: los dos detectores cumplieron 6/6 y 0/4.
- Probada con dobles y en simulación a 44.1 y 48 kHz. Una bajada de ganancia sigue pudiendo causar falsos cortes.
- Serie física de diez tomas: 3/3 cortes útiles con voz y 0/3 falsos. Los cinco cortes, con las dos tempranas, se oyeron limpios. Se mantiene el cierre inmediato.
- Ronda 2, solo en el resumen: el balance espera a la última respuesta, también al copiar, salvo con un cierre sin confirmar. La cabecera separa los cortes útiles de los que tuvieron un fallo y cuenta las tomas no evaluables, de acuerdo con el veredicto. El corte no cambia.

## Práctica 18A.5 · Observar en vivo sin interrumpir

- Nueva ventana con 14 tomas: dos de preparación, dos rondas de cinco escenarios y dos con voz casi al empezar Serena. Muestra en el momento la primera detección de cada detector. Serena siempre termina la frase.
- Dos detectores de la 18A.4, con alineación de 0.3 y 1.5 s, reciben los mismos bloques de una sola captura. Cada uno trabaja en su hilo. La función de audio solo transfiere bloques, con una cola de un segundo que avisa si se desborda.
- Separa cuándo suena lo que decide, cuándo hay muestras suficientes, cuándo se emite el aviso y cuándo se pinta. Un aviso posterior al final de Serena no cuenta como acierto.
- Una primera detección se conserva aunque el audio falle después. Sin ella, solo vale una toma evaluada hasta el final. La falta de alineación se anota y no se reintenta.
- Mide el nivel del eco frente a la calibración como diagnóstico, sin adaptar nada.
- Ronda 2: las dos tomas de preparación también exigen confirmar el cierre del micrófono. Si falta, el aviso se mantiene, también al cancelar, y no se abre otra toma hasta reabrir la práctica. El resumen se puede copiar. Las prácticas anteriores cierran como antes.
- Durante cada toma se suspende la limpieza de memoria de Python, que podía detener el audio más de un bloque.
- Piezas compartidas con las prácticas 18A.2 y 18A.3, que se comportan igual.
- Probada con dobles y en simulación a 44.1 y 48 kHz. Pendiente de la serie física. La 18A.4 se integró en la PR 19.

## Práctica 18A.4 · Detectar por bloques

- Nuevo detector que recibe el audio en bloques de 20 ms y conserva la memoria del remuestreo, el filtro, la resta y Silero. Usa el candidato y los umbrales de la 18A.3, sin cambios.
- Simulación local que lo compara con la toma completa, con alineación de 1.5 y 0.3 s, a 44.1 y 48 kHz. Incluye voces tempranas, deriva, pérdidas de señal y cambios de ganancia. No abre equipos.
- En la simulación coincide con la 18A.3 al alinear con 1.5 s, salvo cuando la señal se pierde después de decidir. Una decisión emitida no se retira. El atraso no crece.
- Límites medidos: una bajada de ganancia de 3 o 6 dB sigue fingiendo una voz, y una voz normal durante la alineación deja la frase sin detección.
- Ronda 2: una toma recortada o un detector parado ya no cuentan como control correcto ni como medición de ritmo. La señal perdida tras el final de la frase no invalida la toma. Silero debe dar una única puntuación real y los bloques, exactamente 20 ms con valores finitos. Los parámetros y las decisiones de las series simuladas no cambian.
- La 18A.3 se integró en la PR 18 y completó su serie física: el candidato cumplió 9/9 y 0/6. Los otros tres métodos, no.

## Práctica 18A.3 · Detectar una voz mientras habla Serena

- Nueva ventana con 17 tomas: calibración, referencia y tres rondas de Serena sola, voz normal, voz suave, teclado, y teclado con voz.
- Compara 6/8 y 6/8 con Silero, sobre el micrófono original y sobre el residuo tras restar a Serena. El candidato, residuo con 6/8 y Silero, se fijó antes de medir. Ningún método conoce el escenario ni las señales.
- Separa aciertos, decisiones prematuras, durante el teclado previo y ambiguas, omisiones, falsos cortes y tomas no evaluables. Solo aprueba con 9/9 y 0/6.
- Las señales TECLEA y HABLA se anotan al pintarse. Una señal tardía invalida la toma. Los resultados se ven al terminar la serie y lo repetido queda anotado.
- Compara, solo como diagnóstico, la alineación con 0.1, 0.3, 0.5 y 1.5 s.
- Piezas compartidas para reutilizar la captura de la 18A.2, la combinación de la 13B y los avisos del flujo. Las prácticas anteriores se comportan igual.
- Ronda 2: una toma que pierde la señal del micrófono se descarta. Antes, restar a Serena de una entrada en ceros podía contar como voz. Las puntuaciones de Silero fuera de 0 a 1 o con otra forma ya no se aceptan, tampoco en la 18A.2. La copia a mitad de la serie no adelanta resultados. Los parámetros del experimento no cambian.
- Probada con dobles y simulación. Pendiente de la serie física. La 18A.2 se integró en la PR 17.

## Práctica 18A.2 · Reducción del eco

- Nueva ventana con tres tomas en silencio. La primera ajusta cómo llega Serena al micrófono y las otras dos miden la resta al volver a abrir el audio, con la misma frase y con otra.
- Compara la entrada original, la resta fija y la realineada sobre las mismas muestras. El tramo que estima el desfase no se puntúa y el ajuste queda congelado.
- Corrige la diferencia de ritmo entre los relojes del micrófono y las bocinas, medida en la calibración. Informa del desfase al principio y al final y de cambios de volumen del micrófono.
- Distingue mejora repetida, mejora en una sola frase, empeoramiento y evidencia insuficiente. El audio se procesa en memoria y se borra tras cada toma.
- La ventana de la 18A permite reutilizar la elección de equipos, la cancelación y el cierre. Su comportamiento no cambia.
- Primera serie física con micrófono USB y bocinas: mejora repetida. La reducción fue de unos 15 dB con la misma frase y con otra nueva. Sin realinear, el eco aumentó unos 4 dB. Queda por medir con otra voz y con teclado.
- Ronda 2: el resumen indica en cada toma si realinear ayuda o perjudica. Informa del cambio de nivel del eco sin atribuirlo al micrófono. El búfer que recibe Silero se borra también si este falla.

## Práctica 18A · Cortes simulados

- Nueva ventana con diez tomas: una calibración y tres rondas con Serena sola, voz y teclado en orden alterno. Compara 6/8, una variante con persistencia de 80 ms más y 8/8 sobre las mismas tramas. Serena siempre termina la frase.
- Se eligen el micrófono y las bocinas. Se localizan por nombre antes de cada toma. Si falta uno, avisa sin abrir otro.
- El resumen separa aciertos tras la señal, prematuros, omisiones y falsos cortes con Serena sola y con teclado. El audio del micrófono no se conserva ni en memoria.
- El flujo de la práctica 13 admite equipos concretos y terminar la frase tras una detección. La 13 y la 13B no cambian.
- Primera serie física con micrófono USB y bocinas. Los tres criterios detectaron 3/3 intervenciones, pero ninguno cumple la referencia: con teclado hubo 3/3 falsos cortes en 6/8 y 2/3 en persistencia y 8/8. Los cortes siguen siendo simulados.
- Ronda 2: la persistencia no cuenta como acierto si su racha empezó en la señal o antes. Dos equipos con el mismo nombre en el mismo sistema de audio ya no se pueden abrir, porque no se distinguen. Los detectores no cambian.

## Práctica 17 · Conversación continua

- Nueva ventana. Tras una respuesta hablada, el micrófono se abre de nuevo para seguir sin decir «Alfred», si se elige al iniciar cada sesión. La voz debe empezar en 6 s y cada llamada admite dos continuaciones.
- «Eso es todo», «Gracias, eso es todo» y «Termina la conversación» terminan la sesión sin consultar. «Alfred» en el seguimiento vuelve a saludar sin enviarse.
- `dialogo.take` admite un límite de inicio que no recorta una frase ya empezada. La 16B separa la transcripción y el envío para reutilizarlos, sin cambiar su comportamiento.
- Modo `--simulado` con respuestas fijas para probar la lógica sin OpenAI. El resumen distingue llamadas, botón y continuaciones, y por qué volvió a esperar el nombre.
- Validada con voz y proveedor reales en dos llamadas: cuatro respuestas, dos en continuación.
- Ronda 2: deletrea en la voz los modelos de componentes, como AS5600, KY-040 o AB-05V, antes de leer unidades. La pantalla y el proveedor conservan el original. Una referencia privada, larga o ambigua queda en pantalla. La 16B no cambia.
- Cierre: la ronda 3 se eligió en los tres pares de una comparación a ciegas. «Serie: …», cualquier mención de un código de autenticación, como «1234 es tu código de verificación», y cualquier valor declarado tras una etiqueta inequívoca, como «El número de serie es abcdefgh y está en la caja.», quedan en pantalla. Un modelo que empieza como otro, como ESP32 y ESP32-S3, llega entero.
- Ronda 3: la voz monta cada referencia nombre a nombre con silencios fijos y deja una pausa antes de seguir la oración. Un dato privado declarado con su valor queda en pantalla aunque no haya modelo. «modelo:AB-05V» se deletrea y «ab-05V» queda en pantalla en vez de leerse como voltios.

## Práctica 16B · Conversación libre por voz

- Nueva ventana con una sesión iniciada a mano. «Alfred» abre una pregunta libre, Small la transcribe, el núcleo existente responde y Serena lo lee. Conserva la personalidad, el contexto de la ventana y el permiso previo antes de enviar nada.
- Solo ofrece consultas de lectura. El núcleo admite ahora una sesión sin propuestas de recuerdos. Las tolerancias de la 16A no se aplican. F9 permite preguntar sin decir el nombre.
- El resumen mide saludo, pausa, Small, IA y Serena sin incluir lo que se dijo. La escucha y el reconocimiento admiten frases de hasta 12 s cuando se piden. Los límites de las demás prácticas no cambian.
- La lectura prepara el siguiente tramo mientras suena el anterior y reduce el silencio que Serena añade a los lados. En la medición simulada, la mediana entre tramos bajó de 2.87 a 0.46 s.
- Se leen completas más respuestas. Se adaptan negritas, unidades, grados, signo menos y decimales solo en la voz, y las frases largas se dividen en pausas naturales. Lo que queda en pantalla indica un motivo sin contenido.
- F9 conserva el ruido de fondo medido y ya no pierde una pregunta inmediata. «Pregunta ahora» aparece cuando la entrada entrega audio.
- `src/escucha16b.py` lee textos fijos para valorar las pausas y el ritmo sin micrófono ni coste.
- La copia hablada deletrea Kp, Ki y Kd como «ka pe», «ka i» y «ka de», con una pausa tras «ka i» antes de «y». La 16B lee a 1.10 en vez de 1.05. El resumen dice «reproducidas por voz».
- `src/escucha16b.py pid` lee en menos de un minuto tres frases con las ganancias.
- Validada con voz, micrófono USB y proveedor reales en tres sesiones. En la última se distinguieron las tres ganancias y la conversación resultó satisfactoria. El ritmo de 1.10 se conserva aunque se percibió algo rápido.

## Práctica 16A · Primera conversación local

- La escucha ya no pierde preguntas cortas cuando la voz baja entre sílabas. Los 80 ms de apertura se suman dentro de una misma voz en lugar de exigirse seguidos. Los umbrales no cambian. El resumen indica si la hora o la fecha se entendió directamente o por una confusión admitida.

- «Alfredo» dicho solo también saluda. Tras el saludo, «Laura» cuenta como «la hora» y «qué día soy» como «qué día es hoy». Son confusiones de Small observadas con voz real o en simulación. Las menciones siguen sin saludar y pasan a ser el control del paso 2. Las prácticas 14 y 15 no cambian.

- Una mención que termina en voz baja ya no se recorta hasta parecer una llamada. Se retira de la 16A el cierre por caída de 20 dB, Small recibe la pausa completa y una llamada dura como máximo 1.2 s. «TE OIGO» sigue la apertura real y el resumen cuenta todos los descartes.

- Silero distingue la voz de otros sonidos durante cada escucha. En simulación, los trastes, golpes, teclado y aparatos dejan de agotar la escucha o impedir su cierre. Las voces de fondo siguen contando como voz. El resumen indica los segundos de ruido sin voz. La primera serie física, con voz algo elevada, dio 3 de 3.

- «Voz suave» añade una apertura más sensible y sostenida, desactivada por defecto. El resumen de «sin actividad» permite comprobar el nivel y la duración que alcanzó la señal antes de transcribir. Se mantiene la activación por nombre aislado.

- Se admite «¿Qué día era hoy?» como pregunta completa. El resumen indica el inicio y la duración de los tramos rechazados en cada escucha. Se mantienen los umbrales y la activación por nombre aislado.

- La primera prueba física reveló omisiones del nombre y una consulta sin clasificar. Se amplió la lista de preguntas sin cambiar la regla de activación. F8 repite el paso fallido y una vista opcional permite inspeccionar la transcripción rechazada durante 15 segundos.

- La PR 12 integró la práctica 15. Se añade una ventana independiente para llamar a Alfred, escuchar el saludo de Serena y preguntar la hora o fecha sin API.
- Se combinan dos escuchas de hasta ocho segundos por intento con cierre antes de reproducir, control por Esc y un resumen de categorías y latencias.
- Se verificaron las consultas de hora y fecha y el control de nombre con Small, Serena y dispositivos simulados.

## Práctica 15 · Un minuto manos libres

- Tras la revisión independiente se muestran fondo, umbral y duración de tramos largos, incluso sin pausa final. Se avisa de un arranque lento, se comunica el cierre sin esperar al reconocimiento y se bloquea el reinicio si el cierre queda sin confirmar.

- Se integró la práctica 14 en la PR 11. Las dos prácticas comparten la clasificación local del nombre aislado.
- La nueva ventana experimental mantiene una entrada de hasta 60 s, permite llamadas durante el reconocimiento y muestra latencia, consumo y descartes. Se cancela con Esc, al minimizar o al cerrar.
- Se probaron el ciclo de captura, los fallos y la cancelación con dobles. Con Small y entrada sintética se detectaron cuatro llamadas sin extras.
- La primera sesión física registró 4/4 llamadas sin extras ni descartes. La espera mediana fue de 2.65 s. El micrófono captó la segunda llamada de la pareja mientras Small analizaba la primera.

## Práctica 14 · Primera medición con voz real

- Tres llamadas detectadas y cero falsas activaciones en cinco controles manuales. Mediana de reconocimiento de 1.67 s para las llamadas. La toma de teclado llegó al límite y se descartó antes de transcribir.

- Ocho tomas para medir llamadas, omisiones y falsas activaciones con Small local. El indicador solo responde al nombre aislado. No hay acciones ni escucha en segundo plano.
- Las prácticas 13 y 13B quedaron integradas en la PR 10 como experimentos independientes.

## Práctica 13B · Primera comparación completada

- En cinco lecturas con micrófono y bocinas, las decisiones simuladas de 6/8 y 6/8 con Silero coincidieron. La regla 8/8 omitió una intervención. El fallo de teclado de la 13 no se reprodujo en esta toma.

- Comparación de los cortes simulados por nivel, nivel con Silero VAD y ocho tramas seguidas. La 13 original mantiene los cortes en vivo.

## Práctica 13 · Primera medición completada

- Las dos intervenciones vocales detuvieron la lectura al empezar a hablar. El teclado provocó un falso corte y el control de silencio terminó sin interrupción.

- Ventana independiente para interrumpir una lectura según el nivel sostenido del micrófono. Calibración con Serena, controles de silencio y teclado, dos intervenciones y resumen sin audio. Sin cambios en la conversación habitual.
- Las prácticas 11 y 12 se integraron en las PR 8 y 9. La síntesis por oraciones permanece como experimento.

## Práctica 12 · Comparación completada

- Cuatro lecturas locales de un mismo guion. Se alterna el orden de las variantes entre pares y se muestran los resultados tras valorar la continuidad. Sin cambios en la conversación principal.
- [Resultados con salida física](docs/PRACTICA12.md). La lectura completa sonó natural en ambas escuchas. Se aplaza la integración por oraciones por la pausa percibida.

## Práctica 11 · Primera medición completada

- Ventana independiente con cinco tomas y dos respuestas fijas. Separa pausa y cierre, transcripción, carga de Serena, síntesis y arranque de salida. El resumen incluye cómo se sintió la espera.
- [Medición con voz real](docs/PRACTICA11.md). La síntesis concentró la mayor parte de la diferencia entre las dos longitudes. La conversación principal mantiene su comportamiento.

## Dictado por pausa · Integrado en la PR 7

- Se confirmaron las tres pruebas con micrófono en la ventana principal, incluidas la negación en ambos modos y la cancelación con borrador anterior.

- F8 con Small y Base cierra tras un segundo de pausa una vez detectada actividad. La casilla de grabación fija recupera el modo anterior. La ventana indica escucha y cálculo por separado y advierte al alcanzar el límite en automático.
- Al cambiar de modo se indica cuánto esperar antes de hablar. Si se cancela una toma o falla, la ventana avisa cuando queda un borrador previo.
- Una pérdida de muestras posterior a la decisión de cierre por pausa ya no descarta la frase capturada. Se siguen rechazando pérdidas anteriores.

## Validación en vivo · Primera medición completada

- Tres frases con cierre tras un segundo de pausa. Métricas de apertura para investigar tomas sin actividad detectada.

## Práctica 10B · Primera medición completada

- Cinco tomas de seis segundos con cuatro cierres simulados y una referencia. Se comparan las negaciones, los finales de frase y la actividad posterior sin modificar el dictado habitual.

## Práctica 10 · En evaluación

- Ventana independiente para medir el cierre por pausa. Distingue tiempo de escucha, cálculo, tiempo total y percepción de corte en seis frases y dos controles sin voz.

## Dictado con Small · PR 6 integrada

- Una descarga incompleta de Small permite seguir con Base en el inicio automático. El guardado sincroniza el temporal antes del reemplazo y el editor avisa si el archivo anterior estaba truncado o era ilegible.

- Whisper Small con glosario editable y local. Base se puede elegir con `--modelo base` y sigue disponible en instalaciones anteriores.
- F8 mantiene el borrador editable. Se probaron la cancelación, las negaciones, los nombres parecidos y la gestión de errores al guardar el vocabulario. La prueba personal de la ventana integrada se completó con Small y Base.

## Práctica 09 · Medición inicial completada

- Tres configuraciones de Small en CPU con las mismas tomas, vocabulario de mecatrónica, frases de control y detección de transcripciones sin voz.

## Práctica 08 · Medición inicial completada

- Comparación opcional de Whisper Base y Small con cuatro bloques de cinco frases, errores por palabra, latencia y recursos.

## Mantenimiento posterior a la PR 2

- Las órdenes de memoria en la ventana funcionan sin clave y el chat respeta el estilo elegido.
- Diagnóstico técnico local separado para voz y registro de errores sin contenido de las consultas.
- Pruebas de permisos, plazos, síntesis, interfaz y arranque. Versiones de voz fijadas y verificación separada de la consola en Windows.

## 0.3.0 · Voz local

- Ventana con dictado por tecla, corrección, atajos locales y conversación opcional. Los recuerdos de esta ventana se descartan al reiniciar la sesión.
- Lectura local con Serena, control de salida e interrupción. El chat solo se lee bajo petición.
- Se preservan las correcciones de la revisión del prototipo sobre tiempos, permisos caducados, carga tardía, filtro de lectura y cancelación previa al envío.
- Dependencias de voz opcionales, verificación de modelos y [guía de instalación](docs/VOZ.md). La consola conserva sus comandos y perfil.

## 0.2.1 · Cierre de la etapa de texto

Corrige los problemas de la auditoría de la v0.2 y separa el núcleo de la consola. Los recuerdos y pendientes se conservan.

**Conversación**
- Los rechazos, fallos y cancelaciones quedan en el contexto: el modelo puede explicarlos y retomarlos. Antes el turno desaparecía.
- Un problema en una herramienta vuelve al modelo para que lo explique o corrija, en lugar de cortar el turno.
- El último turno nunca se pierde por ser largo. El historial crece a 20 turnos y 32 000 caracteres.
- El límite de salida sube de 2 048 a 8 000 tokens y, si se agota, se entrega el texto parcial. `ALFRED_RAZONAMIENTO` es configurable.
- El tiempo de un turno ya no cuenta lo que tarda la persona en decidir. Ctrl+C responde mientras el modelo piensa, también en Windows.
- Cada mensaje incluye la fecha y la hora locales.
- Un corte de red o un error del servidor se reintenta una vez. Las acciones siguen sin reintentarse.
- Un elemento desconocido en la respuesta del proveedor se ignora en lugar de invalidarla. No puede pedir acciones.

**Memoria**
- Los recuerdos autorizados acompañan a toda la conversación, sin depender de coincidencias de palabras.
- La decisión de compartir un recuerdo se toma una vez y se conserva. `/compartir` y `/privado` la cambian. `/usar`, que en la v0.2 duraba una sesión, queda como sinónimo de `/compartir` y es permanente.
- Alfred puede proponer guardar o actualizar un recuerdo. La persona ve el texto exacto y decide.
- `/continuidad si` permite retomar la conversación al volver a abrir Alfred. Desactivada por defecto.
- Cambiar un recuerdo ya no reinicia la conversación; retirarlo, sí. «Recuerda que …» con una pregunta se responde en vez de guardarse.
- La base de datos lleva número de versión y fechas.

**Permisos**
- Se contestan con `s`. `CONFIRMAR` queda reservado para acciones irreversibles o físicas, que aún no existen.
- El permiso para conversar puede ser permanente y se retira con `/privacidad revocar`. `/nuevo` ya no lo retira: solo vacía la conversación y los permisos de acciones.
- Las consultas del equipo quedan cubiertas por ese permiso. Los comandos locales no preguntan, salvo `/olvidar`.
- Abrir un programa o un sitio puede autorizarse por destino durante una conversación.
- Un texto pegado es un solo mensaje y no puede contestar una pregunta. Sin una terminal interactiva no se conceden permisos.
- Un efecto no se repite en un turno ni tras fallar. Las consultas pueden repetirse para verificar un cambio.

**Criterio y presentación**
- Instrucciones nuevas con reglas de desacuerdo, incertidumbre y acciones, y ejemplos de tono. Los tres estilos comparten criterio.
- Aviso local cuando el modelo afirma haber actuado y no hubo acción.
- El código se muestra sin prefijos ni pérdida de tabuladores.
- Se abre la versión de MATLAB más reciente de la carpeta habitual, sin cambiar el código.
- `/consumo` muestra tokens y espera. Los errores dejan tipo y lugar en el registro, sin textos privados.

**Para quien desarrolla**
- Núcleo independiente de la interfaz (`Assistant`, `Interface`) y del proveedor (`Model`). Herramientas declarativas con parámetros validados.
- `conftest.py` con dobles compartidos, pruebas de la consola con teclas reales, `evals/` con 18 conversaciones y pruebas automáticas en Windows para cada cambio.
- Cambios internos incompatibles con la v0.2: `Console` recibe una terminal, `AlfredAgent` recibe catálogo y permisos, y desaparece `tool_definitions.py`.

### Correcciones tras la revisión independiente de Codex

Los cinco hallazgos se reprodujeron y se corrigieron. Sus siete pruebas están en `tests/test_revision_021.py`.

1. **Cancelar invalida las respuestas pendientes.** Un «sí» posterior ya no ejecuta la acción ni concede permisos. Tampoco guarda ni comparte recuerdos, ni autoriza a conversar.
2. **Una petición abandonada no se repite.** El reintento pasa del adaptador al turno, que no lo hace si se canceló, se pulsó Ctrl+C o se agotó el plazo.
3. **Una entrada redirigida no amplía la privacidad.** `/compartir`, `/usar` y `/continuidad si` exigen una terminal interactiva. Las consultas locales y los comandos que restringen siguen disponibles.
4. **Un texto pegado que empieza por un comando no se ejecuta ni se envía.** Lo mismo ocurre con varias líneas de «Recuerda que …». El código y el resto de textos se pegan como antes.
5. **Un recuerdo privado repetido no se revela al modelo.** Solo la persona ve que ya lo tenía, y puede compartirlo sin duplicarlo.

Al revisar la cancelación se corrigieron además otros casos del mismo origen:

- Retirar el permiso para conversar, olvidar o hacer privado un recuerdo y empezar otra conversación cancelan el turno en curso, que antes seguía usando esos datos.
- `cancel()` alcanza también a los turnos que esperaban. Antes podía perderse si llegaba justo al empezar uno.
- Un turno en curso no puede volver a escribir una conversación que se acaba de borrar.
- El registro distingue «No se ejecutó» de «Interrumpida. Resultado desconocido».

## 0.2 · Núcleo de texto

- Conversación continua, historial acotado, referencias entre turnos y tres estilos de respuesta.
- Recuerdos y pendientes locales con persistencia, búsqueda por palabras y permisos de sesión. Comandos de consulta, modificación y borrado.
- Planes estructurados, decisiones secuenciales, límites, cancelación y evidencia local por acción. El fallo de una etapa detiene las siguientes.
- Nuevas consultas de hora y espacio en disco. Corrección de la descripción de MATLAB y comprobación parcial de los lanzamientos.
- Catálogo compartido entre esquemas, permisos y validación. El chat necesita autorización al inicio. Cada lanzamiento y consulta de métricas requiere una confirmación independiente.
- Adaptador de OpenAI sin estado entre turnos, errores aptos para mostrar y registro rotativo en el perfil del usuario. Los antiguos registros del repositorio no se migran.
- Cambios internos incompatibles con v0.1. El agente recibe un proveedor por inyección. Se elimina el registro manual de herramientas por sesión. La consola se inicia con el mismo comando.
- Se conserva la configuración anterior de modelo y clave. El estilo es opcional. La base local se crea al iniciar. No hace falta migrar datos de v0.1.

## 0.1 · Base anterior

Interacción de un turno, una acción por mensaje, información del sistema, aperturas autorizadas, pruebas de validación y ejecución.
