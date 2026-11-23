# Alfred — Arquitectura v0.1

## 1. Objetivo del sistema
Alfred es un asistente personal de inteligencia artificial desarrollado en Python, diseñado para interpretar instrucciones en lenguaje natural y ejecutar acciones autorizadas en una computadora con Windows.

La versión 0.1 tiene como objetivo validar la comunicación entre un modelo de lenguaje y herramientas locales, manteniendo separadas las responsabilidades de interpretación, validación, autorización y ejecución.

### Funcionalidades actuales

- Consultar información del sistema: CPU, RAM y batería.
- Abrir programas incluidos en una lista de permitidos.
- Abrir páginas web autorizadas.
- Validar los argumentos de las herramientas antes de ejecutarlas.
- Solicitar confirmación cuando la política de permisos lo requiere.
- Registrar eventos y errores en un archivo local.

La arquitectura está diseñada para ampliarse progresivamente con nuevas capacidades, como voz, memoria, automatización de Windows e integración con dispositivos externos.


## 2. Estructura del proyecto
```text
Alfred/
├── src/
│   ├── main.py
│   └── alfred/
│       ├── __init__.py
│       ├── agent.py
│       ├── prompts.py
│       ├── llm.py
│       ├── logging_config.py
│       └── tools/
│           ├── __init__.py
│           ├── registry.py
│           ├── tool_definitions.py
│           ├── validation.py
│           ├── permissions.py
│           ├── execution.py
│           ├── programs.py
│           ├── web_pages.py
│           └── system_info.py
├── tests/
│   ├── test_validation.py
│   └── test_execution.py
├── docs/
│   └── architecture_v0.1.md
├── .env.example
├── .gitignore
├── pytest.ini
├── requirements.txt
└── README.md
```

Los archivos `.env`, el entorno virtual `.venv` y los registros de ejecución `logs/` son recursos locales que no deben incluirse en el repositorio.

## 3. Responsabilidades de los módulos

### main.py
Punto de entrada de la aplicación. Configura el logging, crea una instancia de Alfred y gestiona la interacción inicial con el usuario.

### agent.py
Coordina el funcionamiento del asistente, configura sus herramientas y envía las instrucciones del usuario al componente encargado del modelo de lenguaje.

### prompts.py
Contiene las instrucciones base que definen el comportamiento de Alfred, incluyendo restricciones sobre la ejecución de acciones y la comunicación de resultados.

### llm.py
Gestiona la comunicación con OpenAI mediante Responses API. Proporciona al modelo las definiciones de herramientas, recibe las solicitudes de ejecución y entrega sus resultados para generar la respuesta final.

### tools/registry.py
Mantiene un registro de las funciones de Python disponibles para ejecutar como herramientas.

### tools/tool_definitions.py
Define las herramientas que se presentan al modelo mediante esquemas de argumentos.

### tools/validation.py
Comprueba que una solicitud corresponda a una herramienta definida y que sus argumentos cumplan las restricciones establecidas.

### tools/permissions.py
Define las políticas de autorización y proporciona el mecanismo de confirmación explícita del usuario.

### tools/execution.py
Coordina la validación, consulta de permisos y ejecución de herramientas. También convierte las excepciones en respuestas de error estructuradas.

### tools/programs.py
Contiene la lógica para solicitar la apertura de aplicaciones de Windows incluidas en una lista de permitidos.

### tools/web_pages.py
Gestiona las solicitudes para abrir páginas web autorizadas en el navegador predeterminado.

### tools/system_info.py
Obtiene información del estado de la computadora mediante la biblioteca psutil.

### logging_config.py
Configura el sistema de registro de eventos en archivos locales.

## 4. Flujo de ejecución de herramientas

## 5. Validación, permisos y seguridad

## 6. Logging y manejo de errores

## 7. Pruebas realizadas

## 8. Limitaciones actuales y siguientes fases