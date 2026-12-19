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

## Primera comparación con salida física

| Modo | Inicio mediano | Duraciones totales | Transición percibida |
| --- | ---: | --- | --- |
| Completa | 1.94 s | 9.20 s y 9.15 s | Natural en las dos escuchas |
| Por oraciones | 1.07 s | 8.90 s y 8.55 s | Pausa rara en las dos escuchas |

La reproducción por oraciones comenzó 0.87 s antes, aproximadamente un 45 % menos de espera para iniciar la salida. La diferencia entre las medianas de duración total fue de unos 0.45 s. La estimación del hueco entre flujos fue de 0.14 s en ambos intentos por oraciones. No se reportaron cortes. Los datos no permiten atribuir la pausa percibida a ese intervalo, al ritmo de la voz o a la combinación de ambos.

## Decisión

Mantener la lectura habitual y dejar la variante por oraciones como experimento. Dos escuchas por modo de un solo guion bastan para decidir la prioridad actual. Si se retoma, contrastar primero la continuidad con guiones distintos y la misma salida de audio. Esta medición solo cubre la voz de salida y no se puede restar directamente de la espera de la práctica 11.
