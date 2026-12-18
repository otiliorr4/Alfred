# Hoja de ruta

## Etapa de texto · v0.2.1

El núcleo de texto se integró en la PR 1. Se mantiene la consola y su perfil. Las evaluaciones con API real requieren autorización aparte.

## Voz · v0.3 integrada en la PR 2

- [x] Captura por tecla, Whisper Base local, borrador editable y destino explícito.
- [x] Atajos, permisos en pantalla, memoria temporal y reproducción local con Serena M5.
- [x] Interrupción con Esc y pruebas de regresión. El cambio a audífonos Bluetooth funcionó en el prototipo.
- [x] Revisión independiente y seis [comprobaciones manuales](docs/VOZ.md) de la versión integrada. Se observaron errores ocasionales al transcribir algunas frases.

### Siguientes prácticas

1. La [práctica 08](docs/PRACTICA08.md) mostró menos errores y mayor latencia con Small en cuatro bloques de voz real. En la [práctica 09](docs/PRACTICA09.md) comparar pistas de vocabulario y ancho de búsqueda con Small. Revisar silencio, teclado y palabras añadidas antes de elegir el ajuste para la conversación.
2. Medir las esperas antes de cambiar el flujo o introducir audio por partes. Afinar la expresividad de Serena.
3. Probar la interrupción por voz y evitar que Alfred se escuche a sí mismo. Mantener las autorizaciones en pantalla.
4. Evaluar una palabra de activación local con indicador y control del micrófono.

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
