# Navegador común para todos los agentes

El código actual (candidato de estabilización v0.4.3, #462) fija las versiones de Playwright MCP y Playwright Core
e instala las bibliotecas nativas desde los repositorios de Ubuntu durante la
compilación. Chromium Headless Shell es opcional y se instala explícitamente
desde el menú.
Stable v0.4.0 sigue incluyendo el navegador. No se requieren Snap, socket
Docker, nuevos puertos ni descargas al arrancar.

Al iniciar una sesión real, Remote Dev **añade únicamente si falta** el
servidor MCP `playwright` a la configuración privada:

- Codex: `/root/.codex/config.toml` (`[mcp_servers.playwright]`).
- Antigravity CLI: `/root/.gemini/config/mcp_config.json`
  (`mcpServers.playwright`).
- Claude Code, si lo instalamos en el futuro, podrá reutilizar el mismo
  comando: `claude mcp add --scope user playwright -- /usr/local/bin/remote-dev-playwright-mcp`.
  **Este cambio no instala ni configura Claude.**

Si ya existe una definición `playwright` personalizada o deshabilitada,
se respeta. Solo se actualiza automáticamente una entrada de Codex que coincida
exactamente con el formato generado por una versión anterior de Remote Dev,
para añadir `REMOTE_DEV_ROLE=codex`. Las demás opciones permanecen; no se
sobrescriben archivos privados inválidos o inseguros ni se genera TOML no válido.
Los agentes no comparten configuraciones.
Los comandos pasivos como `--help` no alteran estos archivos.

La imagen omite el ejecutable auxiliar FFmpeg de Playwright: no ofrece grabación de vídeo de sesión, pero sí navegación, JavaScript y capturas. Esto no implica que Chromium carezca de código FFmpeg integrado. El MCP se inicia bajo demanda mediante **stdio**, con perfil aislado, y termina al cerrar la sesión del agente. No se abre ningún puerto. Se puede comprobar
la herramienta común con `playwright --version`.

## Instalación externa y persistencia

**Migración tras #439 (aceptación en #462):** v0.4.0 y las Edge anteriores
siguen incluyendo Chromium. El nuevo Compose monta un directorio dedicado por
rol en `/opt/remote-dev/playwright-browsers`, inicialmente vacío si es nuevo.
Antes de recrear un despliegue existente, conserva su imagen y configuración anteriores,
ejecuta `scripts/init-data-layout.py` y `scripts/preflight-data-layout.py`
sobre la raíz del host (con `--include-antigravity` si procede), y en TrueNAS
ejecuta también `scripts/truenas-acl-audit.py`.

Los orígenes son `<DATA_ROOT>/state/codex/browser` y
`<DATA_ROOT>/state/antigravity/browser`. Cada directorio debe ser propiedad
de root, modo 0755, ACL POSIX trivial y montaje ejecutable. El inicializador
no cambia permisos ni contenido preexistente. No compartas orígenes entre
roles ni uses workspace, intercambio o credenciales para estos binarios.

**Diagnóstico de despliegues existentes (#468):** si solo cambiaste la imagen en el YAML anterior, puede faltar el montaje dedicado aunque los agentes arranquen. Desde el shell del host (no dentro de un agente), comprueba los contenedores habilitados sin imprimir su entorno ni secretos:

~~~bash
for c in codex-remote-dev antigravity-remote-dev; do
  echo "=== $c ==="
  sudo docker inspect --format '{{range .Mounts}}{{if eq .Destination "/opt/remote-dev/playwright-browsers"}}{{.Source}} -> {{.Destination}} RW={{.RW}}{{println}}{{end}}{{end}}' "$c"
  sudo docker exec "$c" awk '$5 == "/opt/remote-dev/playwright-browsers" {print $5, $6, $NF}' /proc/self/mountinfo
  sudo docker exec "$c" stat -c '%u:%g %a %d:%i' /opt/remote-dev/playwright-browsers
done
~~~

Omite AGY solo si no está desplegado. Debe haber exactamente un montaje por contenedor habilitado, `RW=true`, opciones `rw` tanto del montaje como del superbloque (última columna del diagnóstico de `mountinfo`), sin `ro` en ninguna de ellas ni `noexec` en el montaje, y propiedad root con modo 0755. Si ambos roles están habilitados, sus orígenes y sus pares dispositivo:inodo (última columna de `stat`) deben ser distintos; si coinciden, no instales hasta corregir el almacenamiento compartido. Si falta, aplica la [migración TrueNAS](truenas-install.es.md#6-actualización-rollback-y-limpieza) con los nuevos orígenes y recrea; si es `ro` o `noexec`, revisa el almacenamiento dedicado con el administrador. No cambies permisos de todo el dataset ni desactives la protección de la raíz de la imagen. Una verificación de una revisión aún no instalada debe fallar sin descargar nada.

Un montaje nuevo y vacío requiere confirmar la instalación en
**6) MCP integrations... → 2) Playwright / Chromium...**. La sesión del
agente no descarga Chromium al arrancar. La verificación offline no instala
nada. Se descarga solo la versión fijada, se verifica el ZIP y el recibo
inmutable, se bloquean instalaciones simultáneas y se publica mediante
renombrado atómico. Una revisión íntegra se reutiliza sin red; una revisión
dañada se rechaza sin sobrescribir ni borrar. Los cambios de versión
requieren la revisión compatible de la imagen. Una revisión íntegra y
compatible ya instalada debe seguir disponible al recrear con el mismo
montaje. El piloto desechable en TrueNAS confirmó este comportamiento y
la recuperación de la misma versión; siguen pendientes el despliegue migrado
completo y el rollback entre versiones. No se debe cambiar la configuración
de producción hasta superar la aceptación de esta migración.

### Actualizaciones y recuperación

Cada imagen fija la revisión de Chromium compatible con su Playwright.
Al actualizar, instala esa revisión desde el mismo menú; las anteriores se
conservan sin seleccionarlas automáticamente. Landlock permite leer/ejecutar
solo la revisión fijada. No existe un selector de versiones ni gestor de
rollback adicional. Para revertir, conserva y vuelve a la imagen anterior
por digest y su Compose compatible; reutiliza la revisión anterior solo si
sigue siendo segura y pasa su recibo de integridad. Una revisión dañada se
rechaza; con el agente detenido, el administrador puede mover únicamente esa
revisión fuera del montaje y volver a instalarla desde el menú. No borres
recursivamente el directorio de estado. El rollback entre dos revisiones
reales sigue pendiente de prueba; no se promete compatibilidad arbitraria.

## Seguridad

Los agentes mantienen su modelo de permisos dentro del contenedor, pero el
lanzador del MCP inicia Node y Chromium con UID/GID `61123`, sin privilegios
ni grupos complementarios, tras limpiar entorno y FDs y aplicar Landlock al
proceso y descendientes. Un supervisor y un guardián de limpieza separados eliminan el
perfil efímero de `/run` al terminar. El guardián es un proceso mínimo de
confianza distinto del UID del navegador: conserva los permisos de limpieza
ya permitidos por el contenedor, no hereda secretos y se marca no depurable
para que Chromium no pueda detenerlo por compartir UID.
Además es el **padre y subreaper** de Node: puede recoger Chromium incluso cuando
Playwright crea grupos de procesos independientes y el supervisor recibe SIGKILL.
El propio supervisor también se marca subreaper y recoge los descendientes si
muere el guardián. Como límite conocido, un SIGKILL durante el brevísimo tramo
entre crear el scratch y arrancar el guardián puede dejar un directorio
huérfano en /run, sin procesos Chromium iniciados. No se necesita instalar nada al iniciar.

El lanzador exige **Landlock ABI 5 o superior** y no inicia Node ni Chromium
si falta. Ante ese fallo, stderr comunica únicamente el tipo de excepción
(`IsolationError`; en algunos hosts sin soporte puede ser `OSError`),
sin imprimir credenciales ni variables privadas.

Chromium sigue con `chromiumSandbox: false`: **no es un sandbox de Chromium
adicional**. Landlock ABI 7 tampoco media todos los sockets UNIX; un socket
accesible para ese UID sigue siendo un riesgo residual. Se mantiene Internet
y acceso a la LAN por decisión del operador, sin aislamiento de red.

**Estado verificado (06-12-2026):** la estable publicada v0.4.0 incluye
Playwright MCP y Chromium Headless Shell `159.0.8154.6` (revisión 1255),
según el manifiesto y Dockerfile de su etiqueta. La investigación anterior
de seguridad #320 sobre `158.0.8127.18` está cerrada; sigue siendo necesaria
la vigilancia #360. Ni ese cierre ni Trivy acreditan ausencia de otras
vulnerabilidades. Limita las pruebas a páginas controladas en loopback
(`127.0.0.1` o `::1`); no se ha aceptado navegación general no confiable.
El CI cubre HTTP/JavaScript/WebSocket mediante MCP, capturas, comprobaciones
negativas de Landlock y limpieza de procesos. Las llamadas reales de ambos
agentes mediante MCP pasaron en TrueNAS Edge el 14-11-2026 (consulta
[aceptación v0.3.0](v0.3.0-acceptance.es.md)). El 06-12-2026 también pasó el
piloto desechable de montajes externos en TrueNAS con el runtime Edge AMD64
publicado de #438: instalación independiente por rol, recreación offline,
rechazo por integridad, recuperación de la misma versión y pruebas MCP y
guardian de ambos roles. Esto no equivale a la aceptación del despliegue
Compose migrado completo, rollback entre versiones ni imagen sin navegador.

Los binarios opcionales viven en el montaje `/opt/remote-dev/playwright-browsers` y no se instalan
en `/tmp` ni se descargan al arrancar.

## Validación

1. Ejecutar `python scripts/test-browser-config.py`.
2. Compilar y comprobar que las capas base y final no contienen Chromium. El piloto de CI instala explícitamente la revisión en un volumen desechable y comprueba ausencia, integridad y aislamiento sin usar una cuenta de agente. La prueba de puesta en cuarentena y reinstalación requiere almacenamiento del host.
3. Abrir sesiones de Codex y AGY y comprobar que su MCP navega exclusivamente por una página
   de prueba controlada en loopback (`127.0.0.1` o `::1`), sin descargas ni acceso a otros equipos LAN.
4. Confirmar que se conservan los MCP personales, credenciales y configuraciones
   existentes, y que no hay nuevos puertos abiertos.
