# Hoja de ruta

## Etapa de texto · v0.2.1

El desarrollo está terminado. Claude auditó la v0.2, Codex revisó la v0.2.1 y los hallazgos de ambos están corregidos. La etapa se cierra cuando la persona propietaria comprueba en su equipo lo que las pruebas automáticas no pueden:

- [ ] La lista de comprobación manual del [README](README.md), con Windows, MATLAB y el modelo reales.
- [ ] Una pasada de `evals/ejecutar.py --ejecutar`, revisando el criterio de cada caso.
- [ ] Unos días de uso real. Lo que moleste de verdad decide los ajustes, no una lista teórica.

Un fallo encontrado ahí se corrige como v0.2.2. Lo demás no reabre la etapa.

## Siguiente: voz · v0.3

Alfred ya puede recibir texto de cualquier interfaz, preguntar, avisar y ser interrumpido. El orden propuesto reduce riesgos: cada paso es útil por sí solo.

1. **Hablar pulsando una tecla.** Grabar, transcribir, `submit` y leer la respuesta. Sin escucha permanente.
2. **Medir la espera** con `/consumo` y los registros. Si molesta, entregar la respuesta por partes para empezar a hablar antes. Es un cambio en `llm.py` y `agent.py` que conviene hacer con datos.
3. **Interrumpir a Alfred** al hablar encima: detener el audio, cerrar la pregunta abierta si la hay, llamar a `cancel()` y anotar qué parte se escuchó. El núcleo ya descarta lo que llegue tarde.
4. **Palabra de activación**, con detección en el propio equipo y un indicador visible del micrófono.

Decisiones pendientes de la persona propietaria: transcripción y voz locales o en la nube, que cambia privacidad y coste; y cómo se confirma por voz una acción delicada. Mientras no se reconozca a quien habla, esas acciones se confirman en pantalla.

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
