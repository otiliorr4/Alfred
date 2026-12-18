# Práctica 10 · ¿Cuándo terminé de hablar?

La ventana de conversación graba seis segundos. Aquí medimos si podemos cerrar antes sin perder palabras. La práctica solo transcribe localmente con Small en CPU y las pistas fijas de [la práctica 09](PRACTICA09.md). No usa el glosario personal, el chat, las herramientas ni la voz de Serena.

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
