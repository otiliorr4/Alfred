# Práctica 12 · Continuidad de la voz

En la práctica 11, una espera de 3.55 s para respuestas breves resultó relativamente natural. Esta comparación aísla la voz de salida para decidir si adelantar la primera oración aporta algo sin perjudicar la segunda. La conversación habitual sigue igual.

## Cuatro escuchas

Usa el [entorno de voz](VOZ.md) con el modelo de Serena instalado. Desde la raíz del repositorio, en PowerShell, ejecuta lo siguiente.

```powershell
.\.venv\Scripts\python.exe src\practica12.py
```

1. Ajusta el volumen y conserva la misma salida durante las cuatro escuchas. La preparación inicial es silenciosa.
2. Pulsa **F8** una vez. No hace falta hablar. Escucha cómo pasa Serena de una oración a la siguiente.
3. Elige **Natural**, **Pausa rara** o **Corte**. Usa Esc si quieres detener y descartar el intento. Un fallo de salida permite volver a intentarlo.
4. Repite hasta completar las cuatro escuchas y pulsa **Copiar resumen**. Anota también si percibiste una diferencia en la espera inicial y qué salida usaste.

El ensayo usa solo un texto fijo de dos oraciones. La ventana no abre el micrófono, no usa el chat, no ejecuta herramientas y no guarda audio. Mezcla el orden de inicio y lo invierte en el segundo par. Los modos y los tiempos se revelan al final.

## Cómo leer las cifras

- **Inicio** mide desde que el trabajador comienza la síntesis hasta el arranque del primer flujo de salida. La carga y la primera síntesis de calentamiento quedan fuera. Estos tiempos excluyen la escucha y la transcripción de la práctica 11.
- **Hueco estimado** solo existe en el modo por oraciones. Es el tiempo entre ambos arranques menos la duración del primer búfer, con mínimo de cero. No mide el silencio dentro del audio ni el retardo real de las bocinas. La valoración al escuchar es fundamental.
- **Total** termina cuando regresa la última reproducción. Incluye la duración de la voz, que puede variar al separar oraciones.

## Decisión

Dos escuchas por modo dan una primera impresión. Si la mejora es difícil de percibir o aparecen cortes, conservar la lectura actual y aplazar la optimización. Si la mejora se percibe y la unión es natural, revisar cancelación y cierre antes de considerar la integración.

En una comprobación local con el motor real y una salida simulada que esperó la duración de cada búfer, el inicio tardó 0.79 s por oraciones y 1.70 s en una sola síntesis. Fue un intento por modo. La continuidad con salida física queda pendiente.
