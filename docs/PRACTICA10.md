# Práctica 10 · ¿Cuándo terminé de hablar?

Para la prueba breve de tres frases, abre [Validación en vivo](#validación-en-vivo).

Para comparar varios márgenes con la misma grabación, pasa a la [práctica 10B](#práctica-10b).

La referencia original es una toma fija de seis segundos. Aquí medimos si podemos cerrar antes sin perder palabras. La práctica solo transcribe localmente con Small en CPU y las pistas fijas de [la práctica 09](PRACTICA09.md). No usa el glosario personal, el chat, las herramientas ni la voz de Serena.

## Probar en Windows

Abre **Alfred - Practica 10** en el equipo preparado. Si prefieres iniciar desde la raíz del repositorio, usa el entorno de [voz](VOZ.md) con Small instalado.

~~~powershell
.\.venv\Scripts\python.exe src\practica10.py
~~~

1. Cierra las otras ventanas de voz para liberar memoria. Espera a que termine de cargar Small. Usa la distancia y el tono habituales.
2. Pulsa **F8** una vez por toma. Guarda silencio medio segundo hasta ver **Habla ahora**. El micrófono se cierra solo. Esc descarta un intento. Si el motor está ocupado puede tardar en devolver el control.
3. En las seis primeras tomas lee la frase indicada. En la quinta, haz una pausa de aproximadamente 0.5 s después de «sensor». En la sexta, haz una pausa de aproximadamente 1 s después de «abras» e intenta terminar la frase aunque el indicador cambie.
4. Marca **Terminé** si el micrófono seguía abierto al terminar de hablar, **Me cortó** si se cerró antes o **No sé** si tienes dudas. Una transcripción incorrecta también cuenta. **Descartar y repetir** es para una interrupción externa o un error al leer.
5. Las dos últimas tomas son sin voz. Primero guarda silencio. Después, en otra toma, espera **Teclea ahora** y escribe algunas letras sin hablar. Pulsa **Continuar** tras cada una, incluso si aparece texto. Se esperan hasta seis segundos.
6. Pulsa **Copiar resumen** al final y pega el resultado antes de cerrar. Solo se copian métricas de los intentos aceptados. También puedes copiar un resumen parcial entre tomas. No se escriben grabaciones ni transcripciones en disco.

## Cómo funciona

El detector lee el audio original en tramas de 20 ms. Estima el fondo con la mediana de los primeros 500 ms y busca cuatro tramas consecutivas al menos 10 dB por encima del fondo, con umbral mínimo de −65 dBFS. Una vez detectada actividad, el umbral baja 4 dB para mantener las sílabas suaves.

Tras 800 ms consecutivos bajo ese segundo umbral, solicita el cierre de la entrada. Si la actividad vuelve antes, continúa escuchando. El recorte de Small conserva las pausas intermedias y añade hasta 200 ms al inicio y 300 ms al final. El detector responde a energía sonora. Un ruido sostenido puede activarlo y una voz débil puede pasar inadvertida.

## Cómo leer el resumen

- **Pausa** indica cierre por inactividad. **Límite** indica que se alcanzaron seis segundos con actividad previa. **Sin actividad** significa que el detector nunca abrió y no hubo inferencia. Una entrada nula o constante da error de captura.
- **Escucha** cuenta las muestras hasta decidir el cierre. El dispositivo puede tardar algo más en cerrarse. La diferencia frente a seis segundos mide tiempo de captura, incluye la calibración más corta y puede incluir cierres prematuros. Las medianas excluyen las dos tomas sin voz.
- **Cálculo** mide la transcripción. **Total** se mide en el trabajador desde antes de abrir el micrófono hasta recibir el texto o descartar la señal. Excluye la carga inicial de Small y el refresco de la pantalla.
- **Errores** mide la distancia por palabras con la normalización de la práctica 09. Se comprueban también la última palabra y el «no» inicial cuando corresponde. Un fallo de reconocimiento por sí solo no demuestra que se haya cortado el audio.
- En los controles, **filtrada** significa que Small no recibió audio. **Actividad sin texto** significa que hubo inferencia. **Texto inesperado** es un falso positivo.

La pausa larga sirve para descubrir el límite. Si se corta, conserva la toma. Antes de cambiar la conversación, contrasta la espera con los cortes percibidos, las negaciones y los controles. Ocho tomas orientan el siguiente ajuste, sin establecer una tasa de fallos de uso diario.

## Primera medición con voz real

Con 800 ms de pausa, la mediana de escucha fue de 3.39 s en seis frases y la de tiempo total de 5.57 s. Una toma llegó al límite. La única interrupción confirmada fue la pausa larga y hubo dos valoraciones dudosas. La negación inicial se conservó en ambas frases negativas. El detector filtró los dos controles. El usuario percibió la respuesta más rápida y pidió un poco más de margen.

## Práctica 10B

Abre **Alfred - Practica 10B** o ejecuta `python src/practica10b.py` en el mismo entorno con Small. La entrada permanece abierta los seis segundos de cada toma. Una sola grabación permite simular cierres de 600, 800, 1000 y 1200 ms y comparar con una referencia sin cierre anticipado. Se mantienen el fondo inicial de medio segundo, las pistas de vocabulario y los márgenes de audio de la 10.

1. Pulsa F8 y espera «Habla ahora». Lee cada frase una vez y guarda silencio al terminar. Las dos primeras son a ritmo natural. En las tres siguientes sigue la pausa que indica la ventana. No necesitas cronometrarte.
2. Revisa las transcripciones y pulsa **Continuar**. Si el dictado falla, conserva el resultado. Descarta la toma si te interrumpieron o leíste otra frase. Esc cancela la operación.
3. Al terminar las cinco tomas, pulsa **Copiar resumen**. El resumen excluye audio y transcripciones. Las frases de prueba nunca se ejecutan.

Cada fila indica el instante en que se habría cerrado el micrófono. La referencia conserva el tramo desde la primera hasta la última actividad detectada. Small procesa cada recorte distinto una vez. Un asterisco marca al menos 80 ms consecutivos de sonido por encima del umbral de apertura después de la decisión. También puede ser ruido.

En el resumen, **actividad posterior**, **final distinto** y **variante con h** enumeran las tomas afectadas, empezando en 1. La variante con h se registra cuando se esperaba «abras» y apareció «habrás» o «habras». Se comprueba el «no» inicial por separado, sin sustituir palabras ni cambiar acciones. Los tiempos y errores por frase siguen el orden de las tomas.

Compara primero con la referencia. Si también falla, el cierre anticipado por sí solo no explica el error. Si una pausa corta deja actividad posterior y pierde el final que sí se recupera con un margen mayor, conviene probar ese margen en vivo. Estos tiempos simulados no miden la espera real de la interfaz ni garantizan que 1000 ms sean suficientes.

## Validación en vivo

La prueba con tres frases conservó las tres últimas palabras y la única negación inicial. Las tres tomas cerraron por pausa y la persona indicó que había terminado de hablar en todas. Las medianas fueron 3.56 s de escucha y 5.52 s hasta obtener texto. La segunda toma tuvo dos errores de palabra. Las métricas no permiten identificar las palabras afectadas. Se eligió un segundo para la [ventana de voz](VOZ.md#dictado-con-f8) por la preferencia de disponer de más margen. Falta validar el flujo integrado con el micrófono real.

En la primera serie de la 10B, las cuatro esperas dieron los mismos errores que la referencia. Las medianas simuladas fueron 3.06, 3.26, 3.46 y 3.66 s. En la segunda toma no se detectó actividad sostenida, así que Small no recibió audio. Las seis palabras de esa frase se contabilizaron como omitidas. Se conservaron las dos negaciones. Se eligió probar un segundo por comodidad, con 200 ms más de margen que en la 10 original.

Abre **Alfred - Validar 1 segundo** o ejecuta `python src/practica10.py --validar`. Esta variante sí cierra el micrófono al detectar un segundo de pausa tras el inicio, con un máximo de seis segundos. No cambia la aplicación habitual.

1. Pulsa F8 por cada una de las tres frases. Espera «Habla ahora». Lee la primera a volumen normal, haz una pausa algo menor de un segundo después de «abras» en la segunda y di la última a tu ritmo.
2. Marca **Terminé**, **Me cortó** o **No sé** según el momento del cierre. Conserva el intento si la transcripción falla o el detector no reconoce actividad.
3. Pulsa **Copiar resumen**. Las métricas incluyen el nivel de fondo, el umbral de apertura y el nivel máximo de una trama después de la calibración en dBFS. **Apertura** indica cuánto duró la mayor racha por encima del umbral hasta alcanzar los 80 ms requeridos. Por ejemplo, 60/80 ms significa que faltó una trama de 20 ms. Una racha de 0 ms significa que ninguna trama alcanzó el umbral. Estos datos no identifican por sí solos si el sonido era voz o ruido.
