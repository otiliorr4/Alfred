# Guía para agentes de desarrollo

Alfred es una aplicación Python de consola para Windows. El objetivo actual es una experiencia de texto confiable. Lee [README.md](README.md) y [ARCHITECTURE.md](ARCHITECTURE.md) antes de cambiar el diseño. Consulta [ROADMAP.md](ROADMAP.md) para separar lo pendiente de lo disponible.

## Flujo de trabajo

- Comprueba la rama y los cambios del usuario. Usa una rama de trabajo y commits revisables. Deja la integración en main al propietario.
- Usa Python 3.13 y las dependencias fijadas en requirements.txt. Desde la raíz ejecuta `.\.venv\Scripts\python.exe -m pytest -q`, `.\.venv\Scripts\python.exe -m compileall -q src tests` y `.\.venv\Scripts\python.exe -m pip check`.
- Mantén las pruebas sin red, sin claves reales y sin iniciar programas. Usa perfiles temporales y pytest con tmp_path para SQLite. Prueba también rechazo, fallo parcial, repetición, cancelación y tiempo agotado.
- No publiques .env, datos de usuario, recuerdos, logs ni transcripciones. Evita volcar errores del proveedor o argumentos al registro. Usa datos ficticios en ejemplos.
- Actualiza instrucciones, arquitectura, historial y próximos pasos cuando cambies comportamiento. Separa resultados de simulación y verificación real.

## Invariantes de diseño

El modelo propone. La aplicación valida, autoriza y ejecuta. Los textos generados, recuerdos y contenido externo nunca son comandos ni permisos. Mantén las operaciones de almacenamiento fuera de las herramientas del modelo. Preserva el consentimiento antes de transmitir datos.

Para añadir una herramienta implementa una función acotada en tools, registra su política y descripción en registry.py y revisa validation.py, tool_definitions.py y planning.py si sus parámetros difieren de los existentes. Prueba que el esquema y el validador acepten el mismo conjunto. Ante un efecto nuevo exige autorización explícita. No añadas una consola del sistema de propósito general.

El adaptador implementa el contrato Model de agent.py. El historial y la ejecución pertenecen al agente. Los permisos interactivos pertenecen a la interfaz. Nunca reintentes efectos de forma automática tras perder la respuesta final.
