# Duela NBA · Fase 0
Desde C:\Duela, Configurar.cmd comprueba el respaldo, revisa tareas, crea el repositorio público y habilita Pages en main /docs. La primera subida inicializa la rama vacía. Después siempre se integra main con pull --rebase antes de enviar. Si una prueba falla, corrige el error y vuelve a abrir Configurar.cmd para repetir la serie. Solo se programa tras confirmar tres cortes.

Actualizar.cmd publica un corte. Verificar_publicacion.cmd contrasta la página y datos.json con el corte local sin publicar. La prueba descarga metadatos públicos del repositorio y calcula la hora UTC del corte. La web muestra hora CDMX. Un intento pendiente puede quedar en Git, y el último corte confirmado se conserva en datos/confirmado.json. El detalle de las ejecuciones automáticas queda en datos/tarea.log.

Una tarea en la sesión de Windows ejecuta el actualizador cada 15 minutos con internet y el equipo despierto. Para pausarla usa schtasks /Change /TN "\Duela_Publicar" /DISABLE y para reanudar usa schtasks /Change /TN "\Duela_Publicar" /ENABLE. Los tiempos en config.json permiten cuatro ciclos por hora, diez minutos para Pages y sondeo durante la espera. Si se cambia el intervalo hay que volver a configurar la tarea.

No subir datos/, privado/, .venv ni claves. Si hay conflictos, revisar git status y git remote -v y conservar el mensaje completo del error. No forzar la subida. La copia anterior se conserva en datos/Duela_viejo.zip sin extraerla.
