# Revisión independiente de Alfred

Lee primero [AGENTS.md](AGENTS.md), [ARCHITECTURE.md](ARCHITECTURE.md) y [README.md](README.md). La referencia histórica es la v0.1. El alcance de v0.2 es la consola de texto. [CHANGELOG.md](CHANGELOG.md) resume el cambio.

## Revisión sugerida

1. Revisa la diferencia de la rama contra main, respetando modificaciones locales. No fusiones por cuenta propia.
2. Sigue un turno desde main.py hasta cli.py, agent.py y llm.py. Comprueba el destino de datos y qué se conserva al ejecutar /nuevo, /editar o /olvidar.
3. Examina planning.py y tools. Intenta un destino no autorizado al final de un plan, una llamada repetida y un rechazo después de un paso válido. Comprueba efectos mediante mocks.
4. Inspecciona tests/test_llm.py para distinguir el SDK real del transporte en memoria. El ejemplo de modelo no constituye una comprobación de acceso. No uses credenciales ni consumas cuota durante la auditoría.
5. Ejecuta la suite indicada en AGENTS.md. Señala problemas reproducibles con prioridad, archivo, pasos, efecto y prueba de regresión sugerida. Explicita cualquier supuesto sobre Windows o el proveedor que siga sin verificarse.

La guía manual del README incluye criterio propio, humor e incertidumbre. Las pruebas de instrucciones comprueban su presencia. La calidad de las respuestas requiere evaluación con el modelo elegido.
