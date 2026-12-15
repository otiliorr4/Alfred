# Hoja de ruta

## v0.2 · Candidata actual

El objetivo es validar la conversación, la memoria controlada por el usuario y las acciones de Windows. La implementación y los límites se detallan en [ARCHITECTURE.md](ARCHITECTURE.md).

Antes de fusionar, realizar una prueba manual con un modelo compatible y presupuesto autorizado. Seguir los ejemplos de [README.md](README.md). Registrar únicamente resultados anonimizados.

- Comprobar que las referencias se resuelven en varios turnos y desaparecen al reiniciar el contexto.
- Evaluar si Alfred admite incertidumbre, detecta una premisa equivocada y adapta el humor a la situación.
- Verificar que la apertura real del Bloc de notas, MATLAB y el navegador coincide con la evidencia observada. Probar también una denegación intermedia.
- Medir latencia y consumo en preguntas simples, planes y fallos. Ajustar límites con esas mediciones.

## Próxima iteración propuesta

1. Convertir las conversaciones de evaluación en casos reproducibles con criterios de aceptación. Mantener la ejecución con coste separada de las pruebas locales.
2. Estudiar cifrado con protección del perfil de Windows, migraciones y revocación entre sesiones simultáneas. Añadir búsqueda semántica solo si los casos reales muestran carencias.
3. Ampliar herramientas según tareas frecuentes. Empezar por lectura de archivos elegidos por el usuario, con límites de tamaño, vista previa y permiso para transmitir extractos.
4. Explorar voz, visión e IoT después de validar identidad, cancelación y permisos fuera de la consola. Estas capacidades siguen pendientes.
