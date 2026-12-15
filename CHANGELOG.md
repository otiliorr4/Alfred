# Historial de cambios

## 0.2 · Versión propuesta para revisión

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
