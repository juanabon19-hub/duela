Se construye desde cero un sistema de proyección de partidos y jugadores de la NBA, con página web pública gratuita. Quien lo usa no sabe programar; quien ejecuta Codex sí.

- Antes de cada fase, **repetir con palabras propias** (máximo 8 líneas) qué se entendió, qué archivos se crearán o tocarán y cuáles no. Esperar confirmación.
- **Una sola fase por sesión.** Al terminar: ejecutar las pruebas, entregar una tabla breve de resultados, guardar en Git, actualizar PROGRESO.md y **detenerse**.
- **Una sola carpeta, un solo repositorio, una sola forma de publicar.** Nada de parches en zip ni copias paralelas. Los cambios se guardan con Git.
- El proyecto vive en **`C:\Duela`**, **fuera de OneDrive y del Escritorio sincronizado** (OneDrive puede bloquear archivos de Git). Ninguna ruta fija a Escritorio, usuario o carpeta: todas relativas.
- No leer completos los archivos grandes (jugada por jugada, bases de datos, caché). Usar muestras, consultas y búsquedas.
- Todo umbral o peso va en **un solo archivo de configuración** (`config.json`) y se justifica con una prueba.
- Las pruebas usan solo lo conocido antes de cada partido, avanzando en el tiempo, con ajuste, validación y prueba final separados. Una mejora que no pasa la prueba **no se muestra** y la página lo dice.
- Pedir intervención del usuario solo si es indispensable, un paso a la vez y en lenguaje simple.
- Mantener PROGRESO.md corto (hecho, pendiente, errores) y AGENTS.md con estas reglas.

Leer REGLAS_HEREDADAS.md antes de trabajar. Publicar solo main /docs. No iniciar otra fase sin confirmación.
