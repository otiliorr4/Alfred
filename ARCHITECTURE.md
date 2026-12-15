# Arquitectura de Alfred v0.2

Este documento describe la ejecución actual. [architecture_v0.1.md](architecture_v0.1.md) queda como referencia histórica.

## Recorrido de una solicitud

1. `src/main.py` lee variables de proceso y el archivo local con `dotenv_values`. Inicializa los registros rotativos, SQLite y el proveedor. Una clave ausente permite iniciar la consola local.
2. `alfred/cli.py` interpreta comandos y confirmaciones. Los comandos locales no se añaden al historial. El texto remoto se imprime como texto, con sangría en líneas adicionales y sin controles de terminal. Nunca se redirige a la entrada.
3. Tras el consentimiento para el chat, la consola selecciona recuerdos por coincidencias y solicita autorización para cualquier entrada nueva. El agente recibe solo los textos permitidos.
4. `agent.py` compone el contexto de sesión y las instrucciones de `prompts.py`. `Model.complete` recibe instrucciones, elementos de entrada, esquemas y tiempo disponible. Devuelve `Reply(text, calls, output)` o lanza `ModelError` con un mensaje apto para mostrar.
5. `llm.py` adapta Responses. La petición fija el destino a OpenAI, deshabilita paralelismo y reintentos automáticos y usa `store=False`. Solo se aceptan respuestas completas. Al solicitar una función, los elementos devueltos, incluido razonamiento cifrado si existe, se reenvían con su `function_call_output` dentro de ese turno. Un proveedor alternativo deberá respetar este contrato de elementos o traducirlos internamente.
6. `planning.py` convierte una llamada o un plan estructurado en acciones canónicas. El modelo elige el orden. Si una decisión depende de una medición, puede pedirla primero y emitir otra llamada al recibirla. No hay procesos autónomos permanentes.
7. `tools/execution.py` revalida cada acción y aplica su política antes de llamar a Python. Los resultados se muestran de inmediato por el canal local y se entregan al modelo para la síntesis. El resumen del modelo puede ser inexacto. La evidencia de la ejecución procede del canal local.
8. Solo un turno completado incorpora pregunta y respuesta a la cola en RAM. Si falla la síntesis se informa del error y de las acciones previas. No hay reintento automático de lanzamientos ni reversión de efectos.

## Estado, límites y costes

| Recurso | Política |
| --- | --- |
| Mensaje | Hasta 6 000 caracteres |
| Historial | Hasta 8 pares completos y 12 000 caracteres combinados. Se retiran los más antiguos primero |
| Recuerdos | Máximo 4 por consulta, hasta 400 caracteres cada uno |
| Salida | 2 048 tokens por llamada, incluidos los que el proveedor destine al razonamiento |
| Ejecución | 8 acciones distintas, hasta 9 llamadas al modelo contando la síntesis |
| Tiempo | 30 s de timeout de transporte como máximo por solicitud y presupuesto de 90 s por turno comprobado entre pasos, incluso tras confirmar |
| Logs | Un archivo de 256 000 bytes y hasta dos respaldos, sin argumentos ni trazas de excepciones |

El presupuesto de tiempo no interrumpe por fuerza una operación del sistema ni una lectura bloqueada. Ctrl+C cancela en la consola. Los caracteres son una aproximación al tamaño del historial. No hay contador exacto de coste. Un plan de acciones independientes reduce viajes al modelo frente a pedir cada paso por separado.

## Herramientas y confianza

`tools/registry.py` asocia función, opciones permitidas, descripción, permiso y texto de autorización. `tool_definitions.py` genera esquemas estrictos. El validador acepta acciones sin entrada o un destino de tipo texto enumerado. Rechaza JSON mal formado, claves repetidas, destinos libres, parámetros adicionales y nombres desconocidos. Un plan se comprueba por completo antes del primer paso. Dentro de un turno no se admite repetir una acción equivalente ni su identificador.

| Acción | Decisión y evidencia |
| --- | --- |
| Fecha y hora | Automática. Fecha local del equipo |
| CPU, RAM, batería y disco | Confirmación independiente. Lectura de psutil o de la unidad. Batería ausente se representa con null |
| Programas | Confirmación por destino. Ruta predeterminada y proceso sin shell. Se observa durante 250 ms |
| Sitios | Confirmación por destino. URL fija y resultado del navegador predeterminado |
| Plan | Vista previa con etiquetas locales. La aprobación de un paso no cubre los demás |
| Persistencia | Solo desde la interfaz, fuera de las funciones del modelo. Editar o borrar requiere confirmación |

Los permisos desconocidos se deniegan. Un fallo o rechazo corta la secuencia. La validación limita las capacidades aunque el modelo ignore las instrucciones. No se dispone de shell, pagos, envío de correo, eliminación de archivos ni lectura de contenido web. Tratar cualquier futura fuente externa como datos sin autoridad. Una autorización debe describir el efecto y la información transmitida.

## Memoria y personalización

`memory.py` almacena entradas con ID creciente, tipo y texto en SQLite. Usa SQL parametrizado, transacciones y `secure_delete`. No garantiza borrado de respaldos. Normaliza acentos y algunos sinónimos para comparar palabras. Desempata por ID más reciente. No usa embeddings ni almacena transcripciones. El perfil se comparte solo con permiso y los recuerdos fijos se reinician al salir. Se presupone una sola consola por perfil. La edición desde otra instancia no invalida en tiempo real los datos ya cargados.

Para una interfaz de voz se pueden reutilizar el agente, el almacén y los callbacks de confirmación y evidencia. Antes hay que trasladar las decisiones de consentimiento de la consola a esa interfaz y verificar la identidad del usuario.
