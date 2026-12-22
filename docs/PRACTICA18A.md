# Práctica 18A · ¿Cuándo habría que parar a Serena?

Queremos poder interrumpir a Alfred con voz normal sin que se detenga al teclear o al oírse por las bocinas. Aquí medimos cuándo **se habría detenido**. Serena termina la frase siempre, también cuando el detector habría cortado. Que siga hablando no es un fallo.

Todo es local. Sin chat, red, transcripción ni acciones. La detección no está conectada a la [práctica 17](PRACTICA17.md).

## Prueba de unos dos minutos

Desde la raíz, con el [entorno de voz](VOZ.md) y Serena instalada:

```powershell
.\.venv\Scripts\python.exe src\practica18a.py
```

1. Comprueba **Micrófono** y **Bocinas**. Se proponen los predeterminados de Windows. Si conectaste algo después de abrir, usa **Buscar equipos**.
2. Pon en Windows un volumen cómodo. La ventana no lo cambia. Mantén el volumen, la posición y los equipos en toda la serie.
3. Pulsa **F8** una vez por toma y sigue la indicación. La cuenta muestra cuánto falta para **AHORA**, a los 1.50 s de salida.
4. Al terminar las diez, pulsa **Copiar resumen**.

| Toma | Qué hacer |
| --- | --- |
| 1 · Calibración | Silencio. Mide cuánto se oye Serena en tu micrófono |
| Serena sola (2, 7 y 9) | Silencio |
| Voz (3, 5 y 10) | Con **AHORA**, di «Alfred, espera» una vez, a voz normal |
| Teclado (4, 6 y 8) | Con **AHORA**, teclea ASDF sin hablar hasta que Serena termine |

Cada tipo pasa una vez por cada posición de la ronda. Conserva los resultados inesperados. **Repetir última** es para distracciones y queda contado en el resumen. Si cambias de volumen, de sitio o de equipo, usa **Reiniciar serie** para volver a calibrar. Los equipos solo se pueden cambiar antes de la calibración.

**Esc**, minimizar o cerrar cancelan la toma y la descartan. Si el audio no confirma el cierre en dos segundos, la ventana lo avisa y no abre otra toma.

## Qué se compara

Los criterios ven las mismas tramas de 20 ms de cada toma. Ninguno conoce el tipo de toma ni la señal.

| Criterio | Qué exige |
| --- | --- |
| 6/8 | El nivel iguala o supera el umbral en seis de las últimas ocho tramas. Es la referencia de la [13](PRACTICA13.md) |
| Persistencia | 6/8 se cumple en cinco ventanas seguidas, 80 ms más. Un fallo reinicia la cuenta. Decide en la quinta ventana |
| 8/8 | Las ocho tramas alcanzan el umbral. Referencia secundaria, no entra en la decisión |

El umbral es el de la 13: el máximo entre −65 dBFS, el fondo de la toma más 10 dB y la referencia de la calibración más 3 dB. El fondo se mide en los 0.8 s anteriores a la salida.

La persistencia queda entre los otros dos. Nunca responde antes que 6/8. Pasados los primeros 0.2 s, donde 8/8 corta la persistencia corta como mucho 40 ms después, si la toma no termina antes. Un ruido que engañe a 8/8 también la engañará. Solo descarta lo que 6/8 acepta por muy poco tiempo.

## Cómo leer el resumen

- **Voz tras la señal** son los aciertos. Un corte a los 1.50 s o antes es **prematuro** y no cuenta como acierto, porque no pudo responder a la señal. Sin corte es una **omisión**.
- Los **falsos cortes** se cuentan por separado con Serena sola y con teclado. La calibración y las tomas descartadas no cuentan.
- El tiempo **tras la señal** incluye la reacción de la persona. No es la latencia desde su voz, que no se mide.
- La **racha 6/8** es el tiempo más largo que 6/8 se mantuvo. No decide nada. Si ningún criterio sirve, indica cuánto se separan la voz y el teclado.
- **Serena sobre el fondo** dice cuánto eco entra. Con auriculares o un volumen muy bajo será pequeño y la prueba no dirá nada del eco.

La referencia piloto para probar después un corte real es 3/3 intervenciones tras la señal y 0/6 cortes en los controles. Si ambos la cumplen, se prefiere 6/8, que es más simple y rápido. Si no la cumple ninguno, el resultado sigue siendo válido. Diez tomas en una habitación no demuestran que funcione en otras condiciones.

## Audio y privacidad

- El micrófono se abre solo en cada toma iniciada y se cierra al terminar. De cada trama se calcula el nivel y el audio se descarta al momento. No se guarda ni vuelve a las bocinas.
- El resumen no contiene audio, nombres de equipos ni rutas.
- Los equipos se recuerdan por nombre y sistema de audio, y se localizan otra vez antes de cada toma. En Windows su número cambia al desconectar uno. Si falta el elegido, la toma no empieza y se avisa. No se abre otro.
- El micrófono y las bocinas deben ser del mismo sistema de audio, MME o WASAPI. Si uno de los dos pierde audio de forma repetida, reinicia la serie y prueba el otro.
- El nivel no identifica a quien habla y no cancela el eco.

## Estado

Implementada y probada con un flujo simulado a 44.1 y 48 kHz. Falta la prueba con micrófono USB y bocinas. No decide todavía si habrá cortes reales en la 18B.
