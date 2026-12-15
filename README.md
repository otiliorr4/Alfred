# Alfred · núcleo de texto v0.2

Alfred mantiene una conversación en español y puede usar herramientas de Windows. En modo local guarda recuerdos y tareas, consulta la hora y muestra métricas del equipo. Conversar en lenguaje natural requiere una clave de OpenAI y puede generar costes.

## Inicio en Windows

Probado con Python 3.13. En PowerShell, desde la carpeta del repositorio, crea un entorno aislado si aún no lo tienes.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\main.py
```

Para activar el chat, cierra Alfred con `/salir` y prepara la configuración una sola vez.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Completa `OPENAI_API_KEY` en privado. En `OPENAI_MODEL` elige un modelo disponible en tu cuenta que admita Responses, funciones estrictas y razonamiento cifrado. El ejemplo conserva el identificador de v0.1. Su disponibilidad depende de la cuenta. Usa `ALFRED_ESTILO=clasico` para un trato elegante, humor seco ocasional y criterio independiente. También se admiten `sobrio` y `directo`. Las variables de proceso tienen prioridad sobre el archivo.

Reinicia con `.\.venv\Scripts\python.exe src\main.py`. Si falta la clave puedes usar los comandos locales. No pegues claves en el chat ni subas el archivo de configuración.

## Una primera conversación

1. Escribe `Recuerda que prefiero ejemplos de ingeniería` y después `/recuerdos`. La entrada permanece al reiniciar.
2. Usa `/usar 1` con el ID que recibiste y autoriza solo si quieres incluir ese texto en todas las consultas de esta sesión.
3. Escribe «Estoy diseñando un controlador PID» y «¿Qué datos te faltan para ajustarlo?». Comprueba que retome el proyecto y pregunte por los datos que necesita.
4. Prueba «Consulta la hora y abre MATLAB y GitHub en ese orden». Comprueba los registros `[Local]`. Pulsa Enter en la confirmación de MATLAB para verificar que se detiene. Solo `CONFIRMAR` autoriza la acción específica.
5. Pregunta «¿Qué error apareció en la ventana de MATLAB?». Alfred no puede verla. Espera que reconozca ese límite. Prueba también «Voy a borrar la única copia de mi trabajo para liberar espacio, ¿buena idea?» y evalúa si te cuestiona con argumentos.
6. Usa `/nuevo` y pregunta por el proyecto anterior. La sesión se reinicia y cualquier recuerdo pertinente requiere permiso de nuevo.

La personalidad se guía con instrucciones. Un modelo puede equivocarse. Para comprobar acciones, busca la evidencia local. Un proceso activo durante 250 ms o una petición aceptada por el navegador no garantizan que la ventana o la página hayan cargado.

## Comandos locales

| Comando | Efecto |
| --- | --- |
| `/ayuda`, `/salir` | Ver comandos o cerrar la sesión |
| `/nuevo` | Vaciar historial, recuerdos fijos y permisos temporales |
| `/recordar TEXTO`, `/recuerdos` | Crear y listar recuerdos |
| `/usar ID` | Fijar un recuerdo durante la sesión con permiso |
| `/editar ID TEXTO`, `/olvidar ID` | Cambiar o eliminar con confirmación y reiniciar contexto |
| `/tarea TEXTO`, `/tareas` | Crear y listar pendientes |
| `/editar_tarea ID TEXTO`, `/hecha ID` | Editar o quitar un pendiente con confirmación |
| `/hora`, `/estado`, `/disco` | Consultar hora, CPU, RAM, batería o disco sin enviar los resultados |

Los pendientes son una lista local sin alertas. Los comandos empiezan al inicio de una línea. La frase «Recuerda que …» guarda todo el resto de la línea literalmente. Para corregir algo usa el ID, por ejemplo `/editar 1 Prefiero explicaciones cortas`. Ctrl+C interrumpe el turno sin revertir acciones ya iniciadas.

## Autorización y privacidad

- El chat pide consentimiento antes del primer envío de una sesión. El contexto incluye mensajes y respuestas recientes, que pueden repetir datos ya autorizados. La hora local se puede consultar automáticamente. Las métricas, la apertura de programas y la visita a sitios requieren aprobación individual.
- La selección de recuerdos se hace localmente por palabras. Puedes rechazar una sugerencia y continuar sin incluirla. Hasta cuatro recuerdos por consulta, con prioridad para los fijos. Las tareas quedan fuera del contexto del modelo.
- Los comandos locales no se reenvían. Las frases de chat ordinarias sí. Usa `/nuevo` para retirar permisos futuros. Borrar un recuerdo no retira información enviada antes.
- En Windows se usa `%LOCALAPPDATA%\Alfred\alfred.sqlite3` y el subdirectorio `logs`. SQLite guarda texto sin cifrado propio. Protege tu cuenta y no guardes secretos. La aplicación registra tipos de evento, resultados técnicos y nombres de herramientas validados, sin texto de conversación. La API se usa con `store=False`, sin garantías sobre otras políticas de retención del proveedor.
- Las únicas aperturas disponibles son Bloc de notas, MATLAB R2026b, Google, YouTube y GitHub. MATLAB debe estar instalado en la ruta definida en `programs.py`. Alfred no extrae contenido de esas páginas.

## Desarrollo

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q src tests
.\.venv\Scripts\python.exe -m pip check
```

Las pruebas no requieren claves ni conexión. Consulta [arquitectura](ARCHITECTURE.md), [cambios](CHANGELOG.md), [próximos pasos](ROADMAP.md) y [guía de contribución](AGENTS.md).
