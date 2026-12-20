# Práctica 15 · Un minuto manos libres

¿Puede Small detectar una segunda llamada mientras todavía procesa la primera? Esta prueba mantiene abierta una sola entrada durante **hasta 60 segundos**. La ventana de conversación sigue funcionando como antes.

## Cómo hacerla

Con el [entorno de voz](VOZ.md) y Small instalado, abre PowerShell en la raíz del repositorio y ejecuta

```powershell
.\.venv\Scripts\python.exe src\practica15.py
```

1. Espera **Listo para empezar**. La carga es local y el micrófono sigue cerrado. Elige un lugar sin conversaciones privadas y deja la ventana visible.
2. Pulsa **F8** o **Iniciar 60 s** una vez. Mantén silencio al principio para medir el fondo. Observa el indicador y el tiempo restante.
3. Sigue **AHORA**. Habla con naturalidad una sola vez por señal. Guarda silencio en los intervalos. En las dos llamadas seguidas, di cada «Alfred» al aparecer su indicación, aunque la pantalla siga analizando la anterior.
4. Cuando aparezca **Minuto completado**, pulsa **Copiar resumen**. Anota si te adelantaste a una indicación y si te resultó natural la espera.

| Segundo aproximado | Indicación | Detecciones esperadas |
| --- | --- | --- |
| 4 | Alfred | 1 |
| 11 | Alfredo | 0 |
| 18 | Alfred llegó temprano, sin pausa tras el nombre | 0 |
| 25 | Teclea ASDF varias veces, sin hablar | 0 |
| 33 | Alfred | 1 |
| 35.5 | Alfred | 1 |
| 43 | ¿Ya terminaste la tarea? | 0 |
| 51 | ¿Alfred? | 1 |

**Esc**, minimizar o cerrar cancela la sesión y descarta los resultados. La ventana debe tener el foco para recibir Esc. El indicador distingue entre cierre solicitado y confirmado, aunque Small siga calculando. Al pedir salir, la ventana espera la confirmación sin bloquear los controles. Si el cierre falla o transcurren dos segundos desde la cancelación sin confirmación, aparece un aviso y se bloquean los reintentos en esa ventana. Ciérrala y comprueba el indicador de Windows.

## Cómo leer los resultados

- **Llamadas** y **activaciones extra** se estiman por la hora de inicio de la actividad. Se espera 4/4 y cero extras. Cada intervalo objetivo admite un acierto. Una segunda detección en el mismo intervalo cuenta como extra. Los tiempos del guion solo se usan para la pantalla y la puntuación.
- **Durante cálculo anterior** indica que el tramo de actividad coincidió al menos en parte con una inferencia previa. Si no aparece, no se demostró esa coincidencia. Verifica en particular los tramos de los segundos 33 y 35.5.
- **Espera** va desde la última trama activa recibida hasta obtener la categoría. Incluye la pausa de un segundo, una posible espera en cola, el remuestreo y el cálculo de Small. Excluye el repintado de pantalla. La mediana considera todas las detecciones, incluidas las extra.
- **Descartes** separa tramos demasiado largos, cola llena y actividad sin pausa completa al cierre. Si se desborda el búfer de seis segundos, se cuenta el tramo una sola vez como largo. Su duración va desde la primera trama activa hasta completar la pausa o terminar el minuto, aunque el desbordamiento ocurra más tarde. Durante ese tramo el micrófono sigue recibiendo audio, pero se pierde el recorte entero. No se suma también como final parcial.
- **Fondo y umbral** muestran el nivel mediano del primer segundo y el límite de apertura en dBFS. Hablar al inicio puede elevar el umbral. Si no llegó ningún recorte a Small, revisa la calibración antes de interpretar los resultados.
- **Entrada** informa el audio procesado. Puede faltar una fracción de segundo por la apertura del dispositivo. Si el arranque supera un segundo, se avisa al detectarlo para evitar esperar un minuto en vano. Menos de 59 s, señal nula, pérdidas de muestras o interrupciones prolongadas invalidan el ensayo.
- **CPU** muestra segundos de proceso y su proporción de la capacidad de todos los procesadores lógicos durante la sesión hasta el cierre de la entrada. **RAM** es el máximo observado del proceso al comenzar y cada segundo de audio. Incluye Small ya cargado y puede omitir picos breves.

## Privacidad y límites

La práctica procesa los recortes en memoria, sin grabaciones en disco ni transcripciones en la interfaz, el resumen o los registros de la práctica. Solo muestra señal visual y categorías. No usa Serena, chat, permisos de conversación ni herramientas. No escucha al iniciar la aplicación ni se rearma al completar el minuto.

Small usa CPU int8 y cuatro hilos. Cada tramo pasa por la misma comprobación que en la [práctica 14](PRACTICA14.md), sin pistas. Una pausa larga tras el nombre puede separar una mención. Otra persona también puede decir «Alfred». La detección nunca autoriza acciones.

En una sesión de 60 s con entrada simulada en tiempo real, voz sintética y Small local se detectaron las cuatro llamadas sin extras ni descartes. La segunda llamada de la pareja coincidió con un cálculo anterior. La mediana de espera fue de 2.84 s.

## Primera sesión con micrófono y voz humana

Se procesaron 59.92 s de audio. La guía registró 4/4 llamadas, cero activaciones extra y cero descartes. Las dos llamadas próximas comenzaron con 2.42 s de separación. La segunda coincidió con el cálculo de la anterior y ambas se detectaron. La espera mediana fue de 2.65 s, incluido un segundo de pausa. El proceso consumió 74.4 s de CPU acumulados entre núcleos, un 7.7 % de la capacidad del equipo, y alcanzó 512 MiB de memoria en las muestras.

Además de las cuatro llamadas se analizaron seis tramos. Tres se clasificaron como voz dudosa y ninguno activó el indicador. Uno coincidió con la ventana del teclado. El resumen no permite identificar qué produjo esos sonidos. Un tramo clasificado como otro texto empezó antes de la señal de la mención, así que no se puede atribuir con certeza al control previsto.

La espera se percibió algo lenta pero aceptable por ahora. Un minuto guiado es insuficiente para estimar falsas activaciones por hora o justificar escucha permanente.

## Revisión posterior al ensayo

La revisión independiente de `bfd451d` no identificó bloqueos para usar la práctica como experimento. Después se corrigieron los avisos de arranque y cierre y el informe de calibración y descartes. El caso simulado de ruido entre los segundos 10 y 60 registra un tramo largo de 50 s sin final parcial. Las pruebas de interfaz usan eventos de Tk en una ventana oculta. El cierre con un controlador físico lento o desconectado y el arranque Bluetooth siguen pendientes de comprobación en hardware.
