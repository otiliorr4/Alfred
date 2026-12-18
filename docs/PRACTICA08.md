# Práctica 08 · Dictado en español

**Objetivo.** Medir si Whisper Small entiende mejor las mismas tomas que Base y cuánto cuesta en tiempo y memoria en la laptop. Esta práctica funciona independientemente de la [ventana de conversación](VOZ.md).

En la primera serie de 20 tomas se registraron 20 errores de 105 palabras para Base y 6 para Small. Las medianas por bloque fueron de 0.54 a 0.57 s y de 1.74 a 1.78 s respectivamente. La [práctica 09](PRACTICA09.md) evalúa el vocabulario con Small.

En esos mismos bloques, las mayores muestras de memoria residente del proceso fueron las siguientes.

| Bloque | Base (MiB) | Small (MiB) |
| --- | ---: | ---: |
| Uso diario | 180 | 286 |
| Mecatrónica | 138 | 285 |
| Conversación | 161 | 314 |
| Números y unidades | 149 | 330 |

Estas lecturas puntuales corresponden a la práctica de dictado sin Serena. El consumo entre muestras o en la aplicación completa puede superar esas cifras.

## Primera vuelta

1. Si ya tienes el acceso **Alfred - Practica 08**, ábrelo. Deja el equipo en la mesa y usa la distancia y el tono que te resultan cómodos. Cierra Serena para liberar memoria.
2. Pulsa **F8** o **Grabar** una vez por frase. Guarda silencio durante 1.5 segundos. Al ver «Habla ahora», lee el texto una vez en los 4.5 segundos restantes.
3. Si te saltaste una palabra o te interrumpieron, pulsa **Repetir anterior** y después F8. Esc cancela la toma o el cálculo. Si no se detecta actividad suficiente, la frase sigue pendiente.
4. Después de las cinco tomas pulsa **Comparar**. Revisa ambas transcripciones. La aplicación no abre programas ni crea recordatorios.
5. Pulsa **Copiar resumen** y pega las métricas donde quieras conservarlas antes de cerrar. No incluye audio ni transcripciones. Si quieres continuar, **Siguiente bloque** ofrece mecatrónica, conversación y números. Mantén condiciones similares en los cuatro bloques.

## Instalación desde otro equipo

Usa Python 3.13 con Tcl/Tk y el entorno indicado en [VOZ.md](VOZ.md). La segunda orden contacta con Hugging Face para preparar Base y [Small](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120). Reutiliza los datos verificados. Small añade unos 486 MB. Los pesos se quedan en la carpeta local excluida de Git.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
.\.venv\Scripts\python.exe src\practica08.py --descargar
.\.venv\Scripts\python.exe src\practica08.py
~~~

## Qué significan las mediciones

- **WER** es la suma de sustituciones, inserciones y omisiones dividida entre el total de palabras de referencia del bloque. Menor es mejor. Se ignoran mayúsculas, puntuación y acentos agudos. Las cifras de 0 a 10 se normalizan a palabras. Una toma válida sin texto claro cuenta como omisión completa.
- **Exactas** indica cuántas frases coinciden después de normalizar. El vector de errores sigue el orden de las cinco frases. Una diferencia de formato puede contar como error aun si el sentido se conserva.
- **Mediana** mide el tiempo de transcripción por frase sin contar captura ni carga. **Carga** incluye la verificación de pesos. El primer modelo también puede pagar la inicialización de bibliotecas.
- **CPU** son segundos de procesador del proceso sumados durante las cinco inferencias. **RAM** es la mayor lectura de memoria residente del proceso al cargar y después de cada inferencia. Incluye la interfaz y las reservas de memoria de las bibliotecas. Es una muestra aproximada.
- Los motores usan CPU int8, cuatro hilos y el mismo recorte de cada toma. Se alterna el orden de los modelos entre bloques y se libera uno antes de cargar el otro.

El audio se mantiene en memoria hasta completar el bloque, descartar la toma o cerrar. No se guardan archivos ni se llama al proveedor de chat. Tras comparar, los textos quedan en la ventana hasta cerrar. Cinco frases sirven como exploración inicial. Para elegir modelo conviene contrastar los cuatro bloques y revisar los errores que afecten al significado.
