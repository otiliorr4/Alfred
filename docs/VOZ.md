# Alfred con Serena

La ventana y la consola se ejecutan desde el mismo repositorio. El reconocimiento de voz y la síntesis se hacen en CPU. Para consultar la hora, el estado del equipo y el disco basta con los modelos locales. La conversación con OpenAI sigue siendo opcional y puede generar costes.

## Preparar Windows

Usa Python 3.13 de 64 bits con Tcl/Tk. Ejecuta los comandos desde la raíz. Si ya tienes el entorno de la consola, omite la primera línea.

~~~powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
.\.venv\Scripts\python.exe -m pip check
~~~

La descarga se inicia solo al pedirla. Contacta con Hugging Face y reutiliza los archivos válidos. Por defecto prepara [Whisper Small](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120) y [Supertonic 3](https://huggingface.co/supertone-oss-archive/supertonic-3/tree/aafc6e32416a594460b32413efc49d7fe4ce6d46) con el perfil M5 de Serena, unos 890 MB en total. Si ya usas Serena y completaste las prácticas 08 y 09, basta con verificar.

~~~powershell
.\.venv\Scripts\python.exe src\voz.py --descargar
.\.venv\Scripts\python.exe src\voz.py --verificar
~~~

Si ya tienes los modelos, puedes copiar los archivos indicados en [hashes.py](../src/alfred/voice/hashes.py) respetando sus subcarpetas y ejecutar solo la verificación. Se comprueban tamaño y SHA-256 antes de cargar. La descarga escribe primero un temporal y reemplaza el destino cuando los datos coinciden. Si los modelos faltan o están dañados, la ventana admite escritura. Repite la descarga y vuelve a abrir Alfred.

## Abrir Alfred

~~~powershell
.\.venv\Scripts\python.exe src\voz.py
~~~

El encabezado muestra **SMALL** o **BASE**. El dictado recomendado es Small con el glosario de la práctica 09, en español, CPU int8, cuatro hilos y ancho de búsqueda 3. En la [práctica 08](PRACTICA08.md) se observaron 286, 285, 314 y 330 MiB de memoria residente del proceso con Small en los cuatro bloques. La ventana con Serena puede consumir más.

Si faltan archivos de Small, por ejemplo tras una descarga interrumpida, el arranque sin argumentos elige Base cuando están todos sus archivos. Si Small está completo pero falla la verificación, se muestra un aviso. La selección explícita con `--modelo` siempre se respeta. En caso de error puedes escribir o elegir el otro modelo al abrir la ventana.

### Usar menos memoria con Base

Para usar [Whisper Base](https://huggingface.co/Systran/faster-whisper-base/tree/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66) sin pistas, cierra la ventana anterior y ejecuta la última línea. La primera solo hace falta si faltan archivos. Base y Serena ocupan unos 550 MB en total. Tanto la descarga como la verificación seleccionan Small salvo que indiques Base.

~~~powershell
.\.venv\Scripts\python.exe src\voz.py --modelo base --descargar
.\.venv\Scripts\python.exe src\voz.py --modelo base --verificar
.\.venv\Scripts\python.exe src\voz.py --modelo base
~~~

### Personalizar Small

Pulsa **Glosario** para editar las pistas iniciales de Alfred, MATLAB, Simulink, Arduino, ESP32 y STM32. Separa términos con comas o saltos de línea. Admite hasta 24 términos, 40 caracteres por término y 240 en total. Quita duplicados sin distinguir mayúsculas. Las pistas pueden influir en el reconocimiento, incluso cuando no las pronuncias.

- **Guardar** aplica los cambios a partir de la siguiente toma y los conserva en `%LOCALAPPDATA%\Alfred\glosario.txt` en texto plano, incluso tras **Nueva sesión**. Evita datos sensibles. El glosario se usa localmente. Revisa el borrador porque una palabra sugerida puede acabar en el chat si decides enviarlo.
- Para desactivar las pistas, vacía la lista y guarda. Para recuperarlas, pulsa **Sin glosario → Predeterminado → Guardar**. **Cancelar** descarta los cambios sin guardar.
- Si el archivo es ilegible, inválido o tiene cero bytes, la ventana avisa y sigue sin pistas. El editor advierte antes de reemplazarlo. Al desactivar las pistas se guarda una línea en blanco para distinguir esta elección de un archivo truncado. Si las desactivaste en una versión previa y aparece el aviso, puedes guardar la lista vacía de nuevo. Base y las prácticas ignoran la lista personal.
- El guardado sincroniza el archivo temporal antes de reemplazar el anterior. Esto reduce el riesgo de pérdida ante un apagado brusco, sin garantizar recuperación ante todo fallo de disco o de energía.

### Dictado con F8

Con Small o Base, pulsa F8 una vez y guarda silencio durante medio segundo hasta «Habla ahora». Tras detectar actividad, la ventana cierra el micrófono al acumular un segundo de pausa. Si reanudas antes de ese segundo, la toma continúa. El máximo sigue siendo seis segundos desde que empieza la grabación. La detección depende del nivel de sonido y un ruido sostenido puede alargar la toma.

Si sueles hacer pausas más largas, marca **Grabación fija · 6 s** antes de pulsar F8. Recupera la captura anterior, con 1.5 s iniciales de calibración. La casilla se bloquea durante las operaciones, conserva su valor al pulsar Nueva sesión y se desmarca al volver a abrir la ventana.

Al cambiar de modo, la ventana indica cuánto tarda la señal. **Espera «Habla ahora»** en cada toma. Si hablas durante la calibración, Alfred puede confundir tu voz con el fondo o perder el inicio de una frase como «No abras MATLAB». El aviso reduce el riesgo, pero el detector no recupera las palabras perdidas.

**Escucha** mide la duración de audio hasta la decisión de cierre. **Cálculo** mide la transcripción local. Ninguna cifra incluye la respuesta del chat ni la síntesis. Si en automático se alcanza el límite, revisa el final de la frase. Esc o una toma fallida conservan el borrador anterior. Revisa el texto, especialmente las negaciones, antes de elegir un destino.

### Comprobación manual

Prueba antes «Alfredo llega tarde», «No abras MATLAB» y una frase nueva con un término del glosario. Verifica que F8 solo rellene el borrador. Las dos primeras frases no deben ofrecer apertura si la transcripción conserva el texto. Revisa especialmente la negación. Ante un error, corrige o borra el borrador.

| Paso | Resultado esperado |
| --- | --- |
| Pulsa F9 al abrir | Serena dice el saludo. La primera carga tarda unos segundos |
| Marca «Leer hora, estado y disco» | Se habilita la lectura de estas consultas hasta desmarcarla o empezar otra sesión |
| Pulsa F8, espera «Habla ahora» y pregunta «¿Qué hora es?» | La pausa cierra la entrada y aparece un borrador editable. No se envía solo |
| Marca «Grabación fija · 6 s» y repite la pregunta tras la señal | Escucha indica 6 s. Desmarca la casilla para volver al cierre por pausa |
| Dicta «No abras MATLAB» después de la señal en ambos modos | Comprueba que el borrador conserva el «no» y que no se ofrece abrir el programa |
| Con el borrador visible, pulsa F8 y cancela con Esc | El estado indica «Se conserva el borrador anterior». Ese texto sigue disponible y no se inicia ninguna acción |
| Revisa el borrador y pulsa «Fecha y hora · Local» | La hora aparece en pantalla y Serena la lee |
| Consulta «Estado del equipo» y pulsa Esc durante la lectura | Se detiene el sonido. F9 repite el resultado sin volver a consultar |
| Solicita «Abre MATLAB» y elige «No» | Se deniega la apertura |
| Pulsa «Nueva sesión» | Se descartan historial, permisos y recuerdos temporales. Se desmarca la lectura automática |

Los atajos exigen una frase reconocida completa. Si no coincide, corrige el borrador. El cambio de canal siempre requiere una decisión en pantalla. Durante la reproducción, F8 se ignora. Prueba el saludo o la hora después de cambiar a audífonos. Si el sonido sigue en las bocinas, revisa la salida predeterminada y reinicia Alfred antes de leer información privada.

## Memoria temporal y estilo

Escribe «Recuerda que prefiero respuestas breves» y pulsa **Recordar en sesión · Local**. La orden guarda el dato en memoria sin leer credenciales ni llamar al proveedor. El diálogo pregunta si podrá acompañar consultas posteriores a OpenAI. Si eliges **No**, el dato queda privado. Si aceptas, todavía tendrás que autorizar el chat. Un recuerdo no se lee automáticamente. Las preguntas con signos de interrogación siguen la ruta del chat.

Al preparar el primer envío al chat, la ventana toma `ALFRED_ESTILO` de la configuración de la consola. Admite `clasico`, `sobrio` y `directo`. Un valor desconocido usa `clasico`. El estilo cambia el tono del texto y conserva la voz M5. Inicia otra sesión para aplicar cambios.

## Privacidad y límites

- El micrófono se activa para una toma al pulsar Grabar o F8. La aplicación procesa el audio en memoria. No hay escucha continua.
- La ventana usa SQLite en memoria. La base persistente y los permisos de la consola permanecen separados. Las consultas locales quedan fuera del historial del modelo.
- Para el chat configura la clave según el [README](../README.md) y pulsa «Enviar a OpenAI». La autorización para compartir texto, contexto y datos necesarios se concede hasta cerrar o reiniciar la sesión. No se envía el audio. El borrado local no retira mensajes ya enviados.
- Las decisiones se toman en pantalla. Una apertura necesita aprobación cada vez. Las operaciones que exigen confirmación fuerte se bloquean en esta interfaz.
- La reproducción de una respuesta del chat requiere F9 o el botón. El filtro admite prosa de hasta 320 caracteres y tres fragmentos de hasta 145 caracteres. Algunos textos se quedan en pantalla. Revisa la respuesta antes de reproducirla porque el filtro no detecta todos los datos sensibles.
- Esc descarta audio pendiente y solicita la cancelación del turno. Puede tardar durante la carga de un motor. Una acción iniciada o una petición ya enviada puede completarse.

## Ubicación de cada pieza

~~~text
Alfred/
├─ src/main.py                  consola de texto
├─ src/voz.py                   voz y preparación explícita de modelos
├─ src/alfred/                  núcleo compartido
│  └─ voice/                    captura, reconocimiento, sesión, ventana y síntesis
├─ tests/voice/                 pruebas sin hardware ni modelos
├─ docs/VOZ.md                  esta guía
└─ models/                      datos locales excluidos de Git
   ├─ whisper-small/
   ├─ whisper-base/             alternativa opcional
   └─ supertonic-3/
~~~

Una copia nueva del repositorio necesita preparar las dependencias y los pesos. La carpeta de prácticas históricas y los accesos directos del prototipo son independientes.

## Diagnóstico local

En Windows, la ventana escribe en `%LOCALAPPDATA%\Alfred\logs\voz\alfred.log`. El registro rota a los 256 000 bytes y conserva dos copias. Los fallos de captura, carga, reproducción o chat indican etapa, tipo y ubicación técnica sin incluir mensajes de excepción, transcripciones ni audio. Si la carpeta de diagnóstico no está disponible, se intenta iniciar la ventana igualmente.

`requirements-voice.txt` aplica `constraints-voice.txt` con las versiones verificadas en Windows y Python 3.13. El flujo de integración comprueba la consola y la instalación completa por separado.

## Validación

Ejecuta `python -m pytest -q tests/voice -rs` con el entorno de voz activo. Las pruebas de ventana usan Tk oculto y pueden omitirse si falta una pantalla. Las de audio requieren las dependencias opcionales. El conjunto automático usa dobles y señales sintéticas. Para evaluar el dictado y la salida física repite la tabla de Windows. Se completaron las seis comprobaciones manuales de la versión integrada de la PR 2. El cambio a audífonos Bluetooth se comprobó en el prototipo. Persisten errores ocasionales de dictado.
