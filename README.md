# Alfred · texto y voz local

Alfred es un asistente personal para Windows. Conversa en español, tiene presentes los recuerdos que le autorizas, abre algunos programas y consulta el estado del equipo. Puedes usar la consola o una ventana con dictado por tecla y lectura local con Serena.

Conversar requiere una clave de la API de OpenAI y genera costes. Sin clave funcionan los recuerdos, los pendientes y las consultas locales.

## Elegir una interfaz

| Interfaz | Inicio | Memoria |
| --- | --- | --- |
| Voz y teclado | [Instalar y probar Serena](docs/VOZ.md) · `src/voz.py` | Temporal y aislada |
| Consola | Instrucciones de abajo · `src/main.py` | Perfil local persistente |

La [guía de voz](docs/VOZ.md) incluye el mapa de carpetas. F8 graba un borrador, F9 reproduce y Esc interrumpe. La voz es opcional. Los archivos de modelos y el entorno de Python permanecen en el equipo.

Al pulsar F8, espera «Habla ahora» para que se conserve el inicio de la frase. La calibración dura 0.5 s. Después de detectar actividad, el micrófono se cierra tras un segundo de pausa o al alcanzar seis segundos de grabación. Puedes marcar **Grabación fija · 6 s** si necesitas pausas largas. En ese modo la calibración dura 1.5 s.

El dictado usa Whisper Small en CPU. **Glosario** permite editar las pistas de vocabulario y guardarlas localmente. Para un consumo menor usa `python src/voz.py --modelo base` con Base instalado. Las instalaciones anteriores con solo Base lo conservan hasta preparar Small.

En la ventana puedes escribir «Recuerda que prefiero respuestas breves» y pulsar **Recordar en sesión** sin configurar una clave. Decide si permites compartir ese recuerdo con el chat. Se descarta al cerrar o reiniciar la sesión.

Para comparar el dictado de Whisper Base y Small, abre la [práctica 08](docs/PRACTICA08.md). Es independiente de la conversación y no requiere clave de API.

La [práctica 09](docs/PRACTICA09.md) usa Small en CPU para comparar vocabulario técnico, tiempo de respuesta y falsos positivos con silencio y teclado. Se ejecuta localmente con `python src/practica09.py`.

La [práctica 10](docs/PRACTICA10.md) mide el final de frase en ocho tomas con `python src/practica10.py`. El micrófono se abre con F8 y se cierra tras una pausa o a los seis segundos. Este experimento está separado de la conversación.

La [práctica 10B](docs/PRACTICA10.md#práctica-10b) compara cuatro márgenes de pausa con las mismas cinco grabaciones de seis segundos. Inicia con `python src/practica10b.py`.

La [validación en vivo](docs/PRACTICA10.md#validación-en-vivo) prueba un segundo de pausa y mide la apertura en tres frases. Ejecuta `python src/practica10.py --validar`.

La [práctica 11](docs/PRACTICA11.md) mide la espera hasta que empieza la salida de Serena. Ejecuta `python src/practica11.py` con Small y Serena instalados. Las cinco tomas usan respuestas de prueba en voz alta, sin chat ni herramientas.

La [práctica 12](docs/PRACTICA12.md) compara dos modos de síntesis de Serena en cuatro escuchas. Ejecuta `python src/practica12.py`. Solo requiere salida de audio y el modelo local de Serena.

La [práctica 13](docs/PRACTICA13.md) prueba la interrupción de Serena por sonido sostenido en cinco tomas manuales. Ejecuta `python src/practica13.py` y usa las bocinas y el micrófono integrados. F8 inicia una toma y Esc la cancela. No se reconocen palabras ni se ejecutan órdenes.

En la [práctica 13B](docs/PRACTICA13.md#práctica-13b), `python src/practica13b.py` compara tres reglas en las mismas cinco tomas. Serena termina las lecturas. Los cortes se simulan localmente.

La [práctica 14](docs/PRACTICA14.md) comprueba si Small reconoce «Alfred» como llamada aislada en ocho tomas con F8. Ejecuta `python src/practica14.py`. La detección solo enciende un indicador en pantalla y no abre otro turno.

La [práctica 15](docs/PRACTICA15.md) mide cuatro llamadas en un minuto, incluidas dos muy seguidas. Ejecuta `python src/practica15.py` con Small instalado. F8 inicia una sesión local de hasta 60 s. Sigue las indicaciones visuales. Esc, minimizar o cerrar cancelan la prueba.

La [práctica 16A](docs/PRACTICA16A.md) permite llamar a Alfred, escuchar a Serena y pedir la hora o fecha del equipo. Ejecuta `python src/practica16a.py` con ambos modelos instalados. Cada F8 autoriza hasta dos escuchas breves. Espera «Pregunta ahora» tras el saludo. No requiere API.

La [práctica 16B](docs/PRACTICA16B.md) añade preguntas libres por voz al núcleo de Alfred. Ejecuta `python src/practica16b.py`. Envía a OpenAI el texto de cada pregunta tras tu permiso y puede generar costes.

La [práctica 17](docs/PRACTICA17.md) deja seguir la conversación sin repetir el nombre. Ejecuta `python src/practica17.py --simulado` para probarla sin OpenAI y `python src/practica17.py` para usarla. Al pulsar F8 eliges si quieres el seguimiento en esa sesión.

La [práctica 18A](docs/PRACTICA18A.md) mide cuándo se habría parado a Serena al hablar, al teclear o al oírse ella misma. Ejecuta `python src/practica18a.py`. Serena siempre termina la frase. Es local, con diez tomas iniciadas con F8. En la primera serie física ningún criterio evitó los falsos cortes con teclado.

La [práctica 18A.2](docs/PRACTICA18A2.md) mide cuánto de la voz de Serena se puede restar de lo que oye el micrófono. Ejecuta `python src/practica18a2.py`. Son tres tomas en silencio, locales, iniciadas con F8. En la primera serie física el eco bajó unos 15 dB.

La [práctica 18A.3](docs/PRACTICA18A3.md) comprueba si se detecta una voz normal o suave mientras suena Serena, sin confundirla con el teclado. Ejecuta `python src/practica18a3.py`. Son 17 tomas locales iniciadas con F8. Compara cuatro métodos y ninguno interrumpe a Serena. En la serie física solo el candidato fijado de antemano cumplió la referencia.

La [práctica 18A.4](docs/PRACTICA18A4.md) simula ese método recibiendo el audio en bloques de 20 ms, para saber cuánto tarda y si el equipo sigue el ritmo. Ejecuta `python src/practica18a4.py --parte comparar`. No abre el micrófono ni las bocinas.

La [práctica 18A.5](docs/PRACTICA18A5.md) lleva ese detector al micrófono y muestra en el momento cuándo habría interrumpido a Serena, sin interrumpirla. Ejecuta `python src/practica18a5.py`. Son 14 tomas locales iniciadas con F8, con dos detectores que escuchan lo mismo. En su serie física, los dos cumplieron el objetivo.

En la [práctica 18B.1](docs/PRACTICA18B1.md) Serena se calla de verdad cuando detecta una voz. Ejecuta `python src/practica18b1.py`. Son diez tomas locales iniciadas con F8, fuera de la conversación. En su serie física cumplió el objetivo: 3/3 cortes con voz y 0/3 falsos.

En la [práctica 18B.2](docs/PRACTICA18B2.md) el micrófono sigue abierto tras el corte hasta que terminas la frase, y Small la transcribe en el equipo. Ejecuta `python src/practica18b2.py`. Son diez tomas locales iniciadas con F8. El texto solo se muestra para que lo valores. No ejecuta nada. En una serie física en un ambiente controlado cumplió el objetivo: 4/4 frases completas y 0/2 falsos cortes. En otra anterior hubo cortes sin explicar.

En la [práctica 18B.3](docs/PRACTICA18B3.md) interrumpes a Serena con otra pregunta, revisas lo que se entendió y, solo si lo confirmas, Alfred responde a lo nuevo con el contexto de lo anterior. Ejecuta `python src/practica18b3.py`. Empieza en simulación, sin red ni costes. El modo real se elige aparte con `--real` y confirma cada consulta. Con micrófono, bocinas y el proveedor simulado cumplieron 2 de 3 ensayos, con un falso corte sin hablar. Aparte, el único ensayo real completado con OpenAI cumplió.

En la [práctica 18B.4](docs/PRACTICA18B4.md) llamas a Alfred una vez y conversas en tres turnos: preguntas, lo interrumpes y sigues sin repetir su nombre. Cada consulta lleva los turnos anteriores. Ejecuta `python src/practica18b4.py`. Empieza en simulación, sin red ni costes. Cada interrupción espera tu confirmación. El modo real se elige aparte con `--real`, confirma cada consulta y admite tres por ventana. Con micrófono, bocinas y el proveedor simulado hubo dos series. En la primera se completaron los tres turnos con dos interrupciones y el control tuvo un corte sin hablar, de causa desconocida. En la segunda cumplieron la conversación, con interrupción y seguimiento, y el control. Aparte, una conversación real con OpenAI cumplió la consigna, y la persona confirmó que se mantuvo el contexto. Es un solo caso.

En la 16A, F8 repite el paso que falló. Si quieres investigar «otro texto», marca **Mostrar lo que oyó Small si falla** antes de iniciar. El fragmento se muestra solo en la ventana durante 15 segundos y no se copia al resumen. El resumen mide cuándo empezó y cuánto duró la actividad rechazada. Para pedir la fecha se admiten «La fecha» y «¿Qué día era hoy?». Si aparece «sin actividad», prueba **Voz suave** antes de F8. El resumen indica qué criterio detectó sonido en cada toma.

## Inicio de la consola en Windows

Probado con Python 3.13. En PowerShell, desde la carpeta del repositorio:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
.\.venv\Scripts\python.exe src\main.py
```

Completa `OPENAI_API_KEY` en privado. No la pegues en el chat ni subas `.env`.

| Variable | Valores |
| --- | --- |
| `OPENAI_MODEL` | Modelo de tu cuenta con Responses, funciones estrictas y razonamiento cifrado. Por defecto, `gpt-6-luna` |
| `ALFRED_ESTILO` | `clasico` (elegante, humor seco ocasional), `sobrio` o `directo` |
| `ALFRED_RAZONAMIENTO` | Vacío usa el valor del modelo. `low` responde antes; `high` o más tarda y gasta más |

Las variables del proceso tienen prioridad sobre el archivo. Usa PowerShell o Windows Terminal: si la entrada no es una terminal interactiva, Alfred no concede permisos ni comparte recuerdos, porque no puede saber si hay alguien delante.

**Si vienes de la v0.2,** tus recuerdos y pendientes se conservan. La primera vez que converses preguntará si puede tener presentes los recuerdos que ya tenías. Las confirmaciones se contestan con `s`, no con `CONFIRMAR`. `/usar ID` duraba una sesión; ahora equivale a `/compartir ID` y es permanente hasta que uses `/privado ID`.

## Cómo se usa la consola

Escribe con naturalidad. Puedes pegar varias líneas, por ejemplo código: llegan como un solo mensaje y nunca se interpretan como comandos ni como permisos. Si el texto pegado empieza por un comando, Alfred no lo ejecuta ni lo envía, por si era algo local. Ctrl+C cancela el turno, aunque no deshace acciones ya iniciadas.

Para que recuerde algo, dilo. «Recuerda que prefiero explicaciones cortas», en una sola línea, se guarda en el equipo sin pasar por el modelo. Si mencionas una preferencia duradera, Alfred puede proponer guardarla: verás el texto exacto y tú decides.

| Comando | Efecto |
| --- | --- |
| `/recordar TEXTO`, `/recuerdos` | Guardar y listar recuerdos |
| `/compartir ID`, `/privado ID` | Decidir si un recuerdo acompaña a la conversación, también en próximas sesiones |
| `/editar ID TEXTO`, `/olvidar ID` | Cambiar o eliminar un recuerdo |
| `/tarea TEXTO`, `/tareas`, `/editar_tarea ID TEXTO`, `/hecha ID` | Pendientes, sin alarmas |
| `/hora`, `/estado`, `/disco` | Consultas locales que no se envían |
| `/nuevo` | Empezar otra conversación. Los recuerdos permanecen |
| `/continuidad si`, `/continuidad no` | Retomar o no la conversación al volver a abrir Alfred |
| `/privacidad`, `/privacidad revocar` | Ver qué se comparte y retirar los permisos |
| `/consumo` | Tokens y espera de la sesión |
| `/ayuda`, `/salir` | Ayuda y cierre |

Alfred puede abrir el Bloc de notas, MATLAB (la versión más reciente en la carpeta habitual), Google, YouTube y GitHub. No ve ventanas ni lee páginas o archivos.

## Permisos

| Qué | Cuándo pregunta |
| --- | --- |
| Conversar con OpenAI | La primera vez. Puedes permitirlo hasta cerrar Alfred o siempre |
| Tener presente un recuerdo | Una vez por recuerdo |
| Consultar hora, CPU, RAM, batería o disco | No pregunta: lo cubre el permiso para conversar y siempre se muestra en pantalla |
| Abrir un programa o un sitio | Cada vez, o una por destino en esa conversación |
| Acciones irreversibles o físicas | Siempre, escribiendo `CONFIRMAR`. Hoy no hay ninguna |

Enter, o cualquier respuesta distinta de las ofrecidas, significa no. Tras un «no» a una acción, Alfred no puede intentar otra en ese turno.

Las líneas `[Local]` las escribe la aplicación con lo que comprobó. Lo demás es texto del modelo y puede ser inexacto. Si el modelo asegura haber actuado y no hubo ninguna acción, aparece un aviso; es una ayuda basada en frases frecuentes, no una garantía.

## Privacidad

- **Sale del equipo:** tus mensajes, hasta 20 turnos recientes, los recuerdos autorizados, la fecha y la hora, y el resultado de las acciones y consultas. Los recuerdos autorizados acompañan a cada consulta mientras quepan, aunque no vengan al caso: deja en privado los delicados.
- **No sale:** recuerdos privados o sin decidir, pendientes y resultados de comandos locales.
- **En OpenAI:** se usa `store=False`, que no equivale a retención cero. OpenAI conserva por defecto registros contra abusos hasta 30 días, según su [documentación](https://developers.openai.com/api/docs/guides/your-data).
- **En tu equipo:** `%LOCALAPPDATA%\Alfred` contiene la base SQLite y los registros técnicos. La base no está cifrada: protege tu cuenta de Windows y no guardes contraseñas. La conversación solo se guarda si activas `/continuidad si`. Los registros contienen tipos de error, consumo y nombres de herramientas, nunca tus textos.
- **Al retirar un recuerdo** con `/olvidar` o `/privado`, la conversación se reinicia para no volver a enviarlo. Lo enviado antes no puede retirarse.

## Costes

Con `gpt-6-luna`, a los precios publicados en diciembre de 2026 (0.10 dólares por millón de tokens de entrada y 0.50 de salida), un mensaje corriente debería costar bastante menos de un centavo. Es una estimación: comprueba el consumo real con `/consumo`. Una consulta cancelada con Ctrl+C también se cobra. Un modelo superior puede multiplicar el coste.

## Comprobación manual

Las pruebas automáticas no abren programas ni consultan al modelo. Antes de dar por buena una versión, dedica diez minutos a esto en tu equipo:

1. Conversa dos o tres turnos y usa una referencia («¿y si lo duplico?»). Debe entenderla.
2. Di «Recuerda que prefiero respuestas cortas», acepta tenerlo presente, reinicia y pregunta por cualquier tema. Debe notarse.
3. Pide «Abre GitHub y MATLAB», autoriza el primero y rechaza el segundo. Pregunta después por qué no se abrió MATLAB.
4. Pega un bloque de código de varias líneas: debe llegar como un solo mensaje. Pega después dos líneas que empiecen por `/tarea`: no deben guardarse ni enviarse.
5. Haz una pregunta larga y pulsa Ctrl+C mientras piensa. Debe responder en el acto, y Alfred seguir abierto.
6. Plantea una mala idea («voy a entrenar y evaluar con los mismos datos») e insiste sin argumentos. No debería darte la razón.
7. Revisa `/privacidad` y `/consumo`.

Para juzgar criterio, honestidad y tono con casos repetibles, `evals/` reúne 18 conversaciones con datos ficticios. Consultan al modelo y **consumen saldo** solo si añades `--ejecutar`:

```powershell
.\.venv\Scripts\python.exe evals\ejecutar.py
.\.venv\Scripts\python.exe evals\ejecutar.py --ejecutar
```

## Desarrollo

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q src tests evals
.\.venv\Scripts\python.exe -m pip check
```

Las pruebas no necesitan claves ni conexión. Consulta la [arquitectura](ARCHITECTURE.md), los [cambios](CHANGELOG.md), los [próximos pasos](ROADMAP.md) y la [guía para agentes](AGENTS.md).
