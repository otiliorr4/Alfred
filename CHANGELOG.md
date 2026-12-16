# Historial de cambios

## 0.2.1 · Cierre de la etapa de texto

Corrige los problemas de la auditoría de la v0.2 y separa el núcleo de la consola. Los recuerdos y pendientes se conservan.

**Conversación**
- Los rechazos, fallos y cancelaciones quedan en el contexto: el modelo puede explicarlos y retomarlos. Antes el turno desaparecía.
- Un problema en una herramienta vuelve al modelo para que lo explique o corrija, en lugar de cortar el turno.
- El último turno nunca se pierde por ser largo. El historial crece a 20 turnos y 32 000 caracteres.
- El límite de salida sube de 2 048 a 8 000 tokens y, si se agota, se entrega el texto parcial. `ALFRED_RAZONAMIENTO` es configurable.
- El tiempo de un turno ya no cuenta lo que tarda la persona en decidir. Ctrl+C responde mientras el modelo piensa, también en Windows.
- Cada mensaje incluye la fecha y la hora locales.
- Un corte de red o un error del servidor se reintenta una vez. Las acciones siguen sin reintentarse.
- Un elemento desconocido en la respuesta del proveedor se ignora en lugar de invalidarla. No puede pedir acciones.

**Memoria**
- Los recuerdos autorizados acompañan a toda la conversación, sin depender de coincidencias de palabras.
- La decisión de compartir un recuerdo se toma una vez y se conserva. `/compartir` y `/privado` la cambian. `/usar` queda como sinónimo de `/compartir` y ahora es permanente.
- Alfred puede proponer guardar o actualizar un recuerdo. La persona ve el texto exacto y decide.
- `/continuidad si` permite retomar la conversación al volver a abrir Alfred. Desactivada por defecto.
- Cambiar un recuerdo ya no reinicia la conversación; retirarlo, sí. «Recuerda que …» con una pregunta se responde en vez de guardarse.
- La base de datos lleva número de versión y fechas.

**Permisos**
- Se contestan con `s`. `CONFIRMAR` queda reservado para acciones irreversibles o físicas, que aún no existen.
- El permiso para conversar puede ser permanente y se retira con `/privacidad revocar`. `/nuevo` ya no lo retira: solo vacía la conversación y los permisos de acciones.
- Las consultas del equipo quedan cubiertas por ese permiso. Los comandos locales no preguntan, salvo `/olvidar`.
- Abrir un programa o un sitio puede autorizarse por destino durante una conversación.
- Un texto pegado es un solo mensaje y no puede contestar una pregunta. Sin una terminal interactiva no se conceden permisos.
- Un efecto no se repite en un turno ni tras fallar. Las consultas pueden repetirse para verificar un cambio.

**Criterio y presentación**
- Instrucciones nuevas con reglas de desacuerdo, incertidumbre y acciones, y ejemplos de tono. Los tres estilos comparten criterio.
- Aviso local cuando el modelo afirma haber actuado y no hubo acción.
- El código se muestra sin prefijos ni pérdida de tabuladores.
- Se abre la versión de MATLAB más reciente de la carpeta habitual, sin cambiar el código.
- `/consumo` muestra tokens y espera. Los errores dejan tipo y lugar en el registro, sin textos privados.

**Para quien desarrolla**
- Núcleo independiente de la interfaz (`Assistant`, `Interface`) y del proveedor (`Model`). Herramientas declarativas con parámetros validados.
- `conftest.py` con dobles compartidos, pruebas de la consola con teclas reales, `evals/` con 18 conversaciones y pruebas automáticas en Windows para cada cambio.
- Cambios internos incompatibles con la v0.2: `Console` recibe una terminal, `AlfredAgent` recibe catálogo y permisos, y desaparece `tool_definitions.py`.

## 0.2 · Núcleo de texto

- Conversación continua, historial acotado, referencias entre turnos y tres estilos de respuesta.
- Recuerdos y pendientes locales con persistencia, búsqueda por palabras y permisos de sesión. Comandos de consulta, modificación y borrado.
- Planes estructurados, decisiones secuenciales, límites, cancelación y evidencia local por acción. El fallo de una etapa detiene las siguientes.
- Nuevas consultas de hora y espacio en disco. Corrección de la descripción de MATLAB y comprobación parcial de los lanzamientos.
- Catálogo compartido entre esquemas, permisos y validación. El chat necesita autorización al inicio. Cada lanzamiento y consulta de métricas requiere una confirmación independiente.
- Adaptador de OpenAI sin estado entre turnos, errores aptos para mostrar y registro rotativo en el perfil del usuario. Los antiguos registros del repositorio no se migran.
- Cambios internos incompatibles con v0.1. El agente recibe un proveedor por inyección. Se elimina el registro manual de herramientas por sesión. La consola se inicia con el mismo comando.
- Se conserva la configuración anterior de modelo y clave. El estilo es opcional. La base local se crea al iniciar. No hace falta migrar datos de v0.1.

## 0.1 · Base anterior

Interacción de un turno, una acción por mensaje, información del sistema, aperturas autorizadas, pruebas de validación y ejecución.
