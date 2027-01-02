# Hoja de ruta

## Etapa de texto · v0.2.1

El núcleo de texto se integró en la PR 1. Se mantiene la consola y su perfil. Las evaluaciones con API real requieren autorización aparte.

## Voz · v0.3 integrada en la PR 2

- [x] Captura por tecla, Whisper Base local, borrador editable y destino explícito.
- [x] Atajos, permisos en pantalla, memoria temporal y reproducción local con Serena M5.
- [x] Interrupción con Esc y pruebas de regresión. El cambio a audífonos Bluetooth funcionó en el prototipo.
- [x] Revisión independiente y seis [comprobaciones manuales](docs/VOZ.md) de la versión integrada. Se observaron errores ocasionales al transcribir algunas frases.

### Dictado con Small integrado en la PR 6

- [x] [Práctica 08](docs/PRACTICA08.md). Comparar Base y Small en cuatro bloques con voz real.
- [x] [Práctica 09](docs/PRACTICA09.md). Medir pistas de vocabulario, latencia y controles sin voz.
- [x] Integrar Small con glosario editable y mantener Base opcional. Probar con audio sintético y dobles.
- [x] Revisión independiente del dictado y correcciones de instalación y guardado.
- [x] Validación de la ventana integrada con voz real, frases nuevas, negaciones, glosario y alternativa Base.

### Dictado por pausa integrado en la PR 7

- [x] [Prácticas 10 y 10B](docs/PRACTICA10.md) y validación de un segundo de pausa en tres frases.
- [x] Revisión independiente, ajustes de avisos y cierre, y tres pruebas manuales en la ventana principal con negación, cambio de modo y Esc.

### Espera local

- [x] [Práctica 11](docs/PRACTICA11.md). Cinco tomas con voz real. Con Serena cargada, las medianas fueron de 3.55 s para la respuesta breve y 4.75 s para la larga.
- [x] [Práctica 12](docs/PRACTICA12.md). La variante por oraciones comenzó 0.87 s antes. En ambas escuchas se percibió una pausa rara. Se conserva la lectura habitual.

### Siguientes prácticas

1. [Prácticas 13 y 13B](docs/PRACTICA13.md). Comparación completada con voz real. Mantener 6/8 como referencia experimental. El falso corte por teclado fue intermitente. Revisar su frecuencia antes de integrar la interrupción en la conversación. Mantener Esc y las autorizaciones en pantalla.
2. [Práctica 14](docs/PRACTICA14.md). Integrada en la PR 11 con tres llamadas detectadas y cero falsas activaciones en cinco controles manuales.
3. [Práctica 15](docs/PRACTICA15.md). Cuatro llamadas detectadas con micrófono real, sin extras ni descartes. Espera mediana de 2.65 s, aceptable por ahora. Revisión independiente completada y ajustes de diagnóstico y cierre probados con dispositivos simulados. Mantener el inicio manual y el límite de un minuto.
4. [Práctica 16A](docs/PRACTICA16A.md). Completada con voz real y revisión independiente. Quedan como [límites conocidos](docs/PRACTICA16A.md#límites-conocidos) las voces de fondo, las menciones con el final casi inaudible y hablar antes de la señal.
5. [Práctica 16B](docs/PRACTICA16B.md). Conversación libre con el núcleo, en una sesión acotada y sin herramientas con efectos. Validada con voz y proveedor reales e integrada en la PR 14. Quedan para después el espaciado de las enumeraciones técnicas, la espera inicial y, si vuelven los rechazos de «Alfredo», un diagnóstico de la llamada con controles separados.
6. [Práctica 17](docs/PRACTICA17.md). Seguir la conversación sin repetir el nombre, con 6 s para empezar y dos continuaciones por llamada. Validada con voz y proveedor reales. Deletrea los modelos de componentes con pausas fijas, elegidas en una escucha a ciegas. Integrada en la PR 15. Después, revisar la naturalidad del deletreo, que suena algo lento y robótico, y ajustar con tiempos reales el plazo y el número de continuaciones.
7. [Práctica 18A](docs/PRACTICA18A.md). Medir con micrófono USB cuándo se habría parado a Serena ante voz, teclado y su propio eco, sin pararla. Medida en una serie física de diez tomas. Los tres criterios detectaron la voz (3/3), pero ninguno evitó los falsos cortes con teclado. Integrada en la PR 16. El corte real y su integración en la conversación (18B) siguen pendientes de resultados y de otra decisión.
8. [Práctica 18A.2](docs/PRACTICA18A2.md). Medir cuánto eco de Serena se puede restar al volver a abrir el audio y con una frase nueva. Medida en una serie física: unos 15 dB menos de eco con las dos frases, siempre que se corrija el retardo de cada apertura. Integrada en la PR 17.
9. [Práctica 18A.3](docs/PRACTICA18A3.md). Comparar cuatro formas de detectar voz normal y suave mientras suena Serena, con controles de teclado y cortes simulados. Completada. En la serie física el candidato cumplió 9/9 con voz y 0/6 en los controles.
10. [Práctica 18A.4](docs/PRACTICA18A4.md). El mismo método por bloques de 20 ms, en simulación. Decide lo mismo que la toma completa y no acumula retraso. Quedan sin resolver los cambios de ganancia y una voz que coincida con la alineación. Integrada en la PR 19.
11. [Práctica 18A.5](docs/PRACTICA18A5.md). Observar en vivo, sin cortar, cuándo decidirían el detector que alinea con 0.3 s y el de 1.5 s. Los dos cumplieron 6/6 y 0/4 en la serie física. Integrada en la PR 20.
12. [Práctica 18B.1](docs/PRACTICA18B1.md). Callar de verdad a Serena con el detector de 0.3 s, en una práctica aislada de diez tomas. Cumplió 3/3 cortes con voz y 0/3 falsos en la serie física, y los cortes se oyeron limpios. Integrada en la PR 21.
13. [Práctica 18B.2](docs/PRACTICA18B2.md). Conservar la frase completa que interrumpe a Serena, desde la primera palabra, y transcribirla en el equipo sin ejecutarla. Cumplió 4/4 frases completas y 0/2 falsos cortes en una serie física en un ambiente controlado. En otra anterior se notaron cortes sin haber hablado. Su causa no se conoce y el diagnóstico está en pausa. Integrada en la PR 22.
14. [Práctica 18B.3](docs/PRACTICA18B3.md). Interrumpir una respuesta con otra pregunta, confirmar el texto en pantalla y recibir la respuesta nueva con el mismo contexto. Una redirección por ensayo, sin herramientas, y simulada por defecto. En la serie física con el proveedor simulado cumplieron 2/3 ensayos. El otro fue un falso corte sin hablar, que no envió nada. La causa sigue abierta: en simulación, un ruido breve corta si coincide con Silero activo por el eco residual. Aparte, un ensayo real con OpenAI cumplió 1/1, con la respuesta en contexto y una espera moderada. Es un solo caso y la confirmación se mantiene. Acortar la espera queda para después. Integrada en la PR 23.
15. [Práctica 18B.4](docs/PRACTICA18B4.md). Conservar el hilo antes, durante y después de una interrupción: una llamada, una pregunta y dos continuaciones, por interrupción o por seguimiento. Simulada por defecto, con cada interrupción confirmada en pantalla. En modo real se confirman todos los textos, con tres consultas por ventana. En la primera serie con micrófono, bocinas y el proveedor simulado se completaron los tres turnos con dos interrupciones y hubo un corte sin hablar en el control. En la segunda cumplieron la conversación, con interrupción y seguimiento, y el control. Aparte, una conversación real con OpenAI cumplió la consigna, y la persona confirmó que se mantuvo el contexto. Es un solo caso y la confirmación se mantiene. La causa de los cortes sin hablar sigue abierta. Quedan como [mejoras posteriores](docs/PRACTICA18B4.md#mejoras-posteriores) la transcripción de términos técnicos, el tiempo hasta que empieza la voz y el diagnóstico de las respuestas que quedan solo en pantalla. Añadir herramientas, más turnos o escucha permanente requiere otra decisión.
16. Comparar por separado la conversación local con una sesión acotada de Realtime, otra con salida de texto y Serena y una de GPT-Live. Antes de transmitir audio o consumir saldo, obtener autorización explícita y definir el límite de gasto. Medir tiempos, precisión, naturalidad y costo. Mantener disponible el modo local.

## Después

| Etapa | Contenido | Requisito previo |
| --- | --- | --- |
| v0.4 · Dispositivos | Un sensor de solo lectura y, después, un actuador de baja energía | Tiempo límite y estado seguro en el propio microcontrolador |
| v0.5 · Archivos y web, solo lectura | Documentos elegidos por la persona y búsquedas | Marcar el contenido externo y no aplicar permisos de conversación tras leerlo |
| v0.6 · Acciones con vista previa | Escribir archivos, Git, MATLAB | Ver el cambio antes y poder deshacerlo |

## Aplazado a propósito

Cada punto indica qué lo haría necesario. Sin esa señal, no merece el coste.

| Idea | Cuándo reconsiderarla |
| --- | --- |
| Embeddings o búsqueda semántica | Si los recuerdos autorizados dejan de caber en el contexto y las evaluaciones muestran olvidos |
| Cifrar la base | Antes de guardar secretos o si otras personas usan la misma cuenta de Windows |
| Resumir conversaciones antiguas con el modelo | Si 20 turnos se quedan cortos en el uso real |
| Pendientes y recordatorios desde la conversación | Cuando exista un proceso que pueda avisar a una hora |
| Segundo proveedor de modelos | Cuando haya un motivo concreto. El contrato ya es neutral |
| Marcos de agentes, varios agentes o microservicios | No se prevé. El ciclo propio cabe en un archivo y se puede probar entero |
