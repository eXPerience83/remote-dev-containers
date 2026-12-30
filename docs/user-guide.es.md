# Guía de uso de Remote Dev

Esta guía cubre el uso diario normal **después de instalar Remote Dev**. Para la entrada de instalación en TrueNAS SCALE, empieza por el [README en español](../README.es.md#instalar-en-truenas-scale).

Hay versiones estables para el alcance acotado AMD64, un usuario y red privada de confianza; Edge sigue siendo experimental. Codex es el agente de referencia. Antigravity continúa como rol experimental habilitado de forma explícita; su comportamiento de proyectos/sesiones, ciclo de vida y modos de aprobación se ha validado en TrueNAS real para las versiones registradas en la evidencia de los issues correspondientes.

## Primeros pasos

1. Abre el launcher privado y el terminal Codex; autentícate con la contraseña web configurada para ese endpoint. El launcher no autentica por sí mismo.
2. Utiliza **7 — Sign in to GitHub CLI** si necesitas repositorios privados de GitHub. Este acceso es independiente de la cuenta del agente y de la autenticación MCP opcional.
3. Utiliza **3 — Projects...** para seleccionar o crear un proyecto. Para clonar un repositorio, abre **9 — Open container shell** y ejecuta Git desde `/workspace` con un nombre válido de hijo directo. Crear desde el menú solo genera una carpeta vacía.
4. Regresa al menú, comprueba `Project:`, selecciona **4 — Approval settings...** si necesitas otra política de confirmación y elige **1 — Start** o **2 — Resume/Continue**. En el primer acceso sigue el login propio del agente; Codex también ofrece código de dispositivo en **5 — Manage Codex...**. Si falta Antigravity, primero debes instalarlo explícitamente.
5. Usa **6 — MCP integrations...** para configurar Context7 opcional u otras integraciones admitidas; consulta el [mapa de menús](menu-interaction-audit.es.md) antes de cambiar ajustes. Usa **8 — Run diagnostics** ante problemas. No incluyas contraseñas, tokens ni diagnósticos privados en los issues.
6. Si [Exchange](exchange.es.md) está habilitado, coloca los archivos de intercambio en `/exchange` y pide expresamente al agente que lea/escriba allí. Si no, trabaja en el proyecto seleccionado y privado del rol.

## 1. Modelo mental

Cada servicio de agente tiene su árbol de workspace privado:

```text
Servicio de rol Remote Dev
/workspace/                    <- raíz que agrupa proyectos
├── pollenlevels/              <- un proyecto / ruta exacta
├── remote-dev-containers/     <- otro proyecto / ruta exacta
└── feature-worktree/          <- ruta distinta aunque sea el mismo repo Git
```

`/workspace` es la **raíz que agrupa proyectos**, no el directorio de trabajo normal del repositorio. Antes de iniciar o reanudar un agente, Remote Dev selecciona un hijo directo validado, por ejemplo `/workspace/pollenlevels`.

Seleccionar un proyecto cambia el directorio de trabajo predeterminado del agente; **no** crea aislamiento de sistema de archivos entre proyectos hermanos. Todo el montaje `/workspace` privado del rol sigue disponible para los procesos de ese contenedor. Codex y Antigravity usan árboles de workspace y estado privados distintos, así que no debes asumir que un proyecto visible en un rol existe también en el otro.

La autenticación, configuración y el historial de sesiones del agente viven en el estado persistente privado del rol, no dentro del checkout del proyecto. Por eso borrar o renombrar un proyecto no elimina automáticamente el historial de sesiones del agente.

### Atajos del menú principal (cambiados en #351)

Codex y Antigravity comparten una navegación compacta. Los rótulos del menú real permanecen en inglés:

| Tecla | Codex | Antigravity |
| --- | --- | --- |
| 1 | Start Codex | Start Antigravity |
| 2 | Resume session (current project) | Continue latest session (current project) |
| 3 | Projects... | Projects... |
| 4 | Approval settings... | Approval settings... |
| 5 | Manage Codex... | Manage Antigravity... |
| 6 | MCP integrations... | MCP integrations... |
| 7 | Sign in to GitHub CLI | Sign in to GitHub CLI |
| 8 | Run diagnostics | Run diagnostics |
| 9 | Open container shell | Open container shell |
| L | About & licenses... | About & licenses... |
| 0 | Exit this tmux session | Exit this tmux session |

**Migración desde el menú anterior de 12 opciones (#118/#126):** los atajos numéricos **5–12 cambian de significado**. El antiguo `5` (actualizar Codex / instalar AGY) pasa a `5 → 1`; el antiguo `6` (quitar actualización de Codex / actualizar AGY), a `5 → 2`; el antiguo `7` (MCP), a `6`; el antiguo `8` (login Codex / información login AGY), a `5 → 3`; los anteriores `9` (GitHub), `10` (diagnósticos), `11` (shell) y `12` (salir) pasan a `7`, `8`, `9` y `0`. Hay que actualizar los scripts o secuencias de teclas anteriores. El rol de recuperación **Shell** conserva sus atajos numéricos. **L — About & licenses...** está disponible en los tres roles: consulta sin red la licencia del proyecto, el inventario y los avisos incluidos, los copyright/licencias comunes de Ubuntu y las condiciones de proveedores opcionales. Pulsa `q` para cerrar el visor o `Esc` para cancelar el selector; `0` vuelve al menú anterior. El inventario describe la imagen, no las instalaciones opcionales posteriores.

`Manage Codex...` agrupa actualización opcional oficial, eliminación/vuelta al ejecutable incluido y login con código de dispositivo. `Manage Antigravity...` agrupa instalación/actualización explícita de Google e información sobre su login nativo (se realiza al abrir el CLI). Ambos muestran el estado ligero sin red; ver el menú no descarga ni instala nada. Cada operación conserva controles y confirmaciones propios. Antigravity permite **Install** únicamente si falta y **Update** si ya existe (incluso dañada); con estado desconocido, bloquea ambas operaciones hasta aclararlo con diagnósticos. «Review pending» se indica expresamente, no implica certificación. Los ajustes de aprobación mantienen la elección configurada o **solo para el próximo lanzamiento**; el detalle Guarded y sus presets de AGY se consultan en ese submenú. Los estados `BLOCKED` siguen visibles en el menú principal de AGY. Los submenús y el selector de proyectos muestran `0) Back` (se conservan los alias anteriores de manera invisible) y la reanudación sigue siendo específica del proveedor (`codex resume` frente a `--continue` de AGY, y `/resume` para conversaciones anteriores).

**Auditoría de todo el árbol de menús (#357):** [matriz de navegación, acciones y confirmaciones](menu-interaction-audit.es.md). La opción `6 → 1 → 2` de Context7 ahora pide `y/N` en ambos agentes: aceptar inicia la sonda MCP sobre documentación pública de Requests y cancelar no hace solicitudes. El alta inicial de Context7 también pide y/N en los dos agentes (Codex ofrece a continuación sus opciones de autenticación). Las reparaciones y eliminaciones de Context7 requieren escribir `REINSTALL` y `REMOVE` exactamente, respectivamente. Los presets Guarded persistentes de Antigravity también solicitan `y/N`. El rol Shell de emergencia muestra `0 Exit`, pero acepta el antiguo `4` como alias. Los submenús de autenticación de Context7 de Codex y selección de versión de la CLI también muestran `0 Cancel` (los antiguos 5 / 3 siguen funcionando). Las operaciones de autenticación e instalación siguen usando sus flujos particulares, sin mezclar credenciales.

En ambos agentes, **Manage → 4** o `remote-dev-version --tools` muestra sin red las versiones incluidas, el agente activo, el estado privado de Go y la revisión de Chromium. En el servicio del agente, verifica el navegador instalado con el recibo de la imagen. Es normal que falte el navegador opcional. Si falla la integridad, el comando devuelve un código de error y sigue mostrando las demás herramientas. Shell y los usuarios sin privilegios ven solo la revisión compatible. Una ruta de mise puede ser un intermediario. Consulta la configuración del proyecto y, para Go, ejecuta `remote-dev-tools go version` en su directorio.

Usa **MCP integrations → Playwright / Chromium → 3** para consultar sin red el bundle y el navegador. La revisión compatible sale del recibo inmutable. La ausencia del navegador se distingue de un fallo de integridad. Si falta, elige la opción 2 del mismo menú para instalar la revisión exacta. Las revisiones anteriores permanecen separadas. En Codex, `remote-dev-codex-runtime available` consulta los metadatos oficiales a petición y muestra la versión candidata y el hash de GitHub sin instalarla.

Usa **Manage → 6** para consultar la versión del proveedor. En Antigravity, `remote-dev-antigravity available` muestra la versión Linux AMD64 del manifiesto de Google. La consulta deja intacta la instalación. La acción de actualización conserva sus comprobaciones de compatibilidad e integridad.

### Toolchain opcional de Go

El piloto de Go está pendiente de publicación. Usa una compilación de desarrollo que lo incluya. Las imágenes Stable y latest de v0.4.3 carecen de estos comandos. Usa **Manage → 5 → Optional tools** o la CLI en cualquiera de los dos roles. El montaje privado de mise conserva instalaciones, recibos y cachés. El estado limpio de v0.4.3 se reutiliza sin conversión. Cada rol instala su propia copia. El arranque funciona sin descargas y el PATH de servicios sigue independiente.

```sh
remote-dev-tools status
remote-dev-tools available
remote-dev-tools install 1.27.5
remote-dev-tools go version
remote-dev-tools go test ./...
remote-dev-tools plan
remote-dev-tools update-all --yes
```

Consultar versiones disponibles y adquirirlas requiere red. Go se ejecuta en el proyecto actual con `GOTOOLCHAIN=local`. La versión solicitada debe estar admitida e instalada. Se comprueban las declaraciones de módulo, workspace, `.go-version`, `.tool-versions` y mise sin ejecutar tareas del proyecto. Desde un subdirectorio se revisan también los directorios superiores hasta el repositorio o el límite del proyecto en el workspace. Si `mise.lock` fija Go, el artefacto de la plataforma debe coincidir con el aprobado. Los conflictos y las versiones incompatibles detienen la operación. Las dependencias del proyecto pueden requerir su propio acceso a red.

La opción inicial `-C` selecciona el proyecto para la toolchain y `GOWORK`. Se conservan las rutas de módulos privados del entorno y de la configuración guardada de Go. Si se interrumpe la retirada, repite el mismo comando `remove VERSION` antes de reinstalar.

La directiva `go` del `go.mod` más cercano y del `go.work` aplicable fija un mínimo. En un workspace solo `go.work` aporta la recomendación `toolchain`. Los pines del repositorio siguen vigentes. Por ejemplo, un proyecto con `go 1.26` puede usar Go 1.27.4 activo si no fija una versión exacta. Si la versión activa es demasiado antigua, la versión admitida que exige el proyecto debe estar ya instalada.

Usa `update` para Go. La acción conjunta omite runtimes ausentes e informa de fallos individuales. `rollback` intercambia la versión activa y la anterior tras verificarlas. Un pin del proyecto puede seguir eligiendo la otra versión. `recover` verifica la copia anterior, aísla la copia activa dañada para inspeccionarla y reactiva la anterior. Si la copia activa está dañada o falta y no hay versión anterior, usa Manage → 5 → 10 o `recover --reinstall`. Esta acción descarga explícitamente la misma versión fijada. Si falla la descarga, se conservan los archivos existentes. `clean` despeja la caché y restos identificados. Revisa los pines del proyecto antes de `remove VERSION`. Retirar la anterior elimina esa opción de vuelta atrás.

El estado muestra los bytes asignados a la caché de Go y el tamaño verificado de cada versión. Reserva espacio para ambas versiones al actualizar. El piloto AMD64 usó unos 245 MB por versión, más la caché de compilación y la preparación temporal. Mantén el montaje ejecutable privado de cada rol y comprueba el espacio libre antes de instalar.

Al ejecutar `remote-dev-tools go install .`, el binario del proyecto se guarda en el directorio privado `GOPATH/bin` del rol. Consulta su ubicación con `remote-dev-tools go env GOPATH`. La limpieza de caché conserva estos binarios y el asistente mantiene intacto el PATH de los servicios.

Queda por comprobar en TrueNAS el montaje ejecutable, la persistencia tras recreación, la compilación sin red y la recuperación de cada rol.

## 2. Seleccionar, crear o borrar un proyecto

Las sesiones gestionadas de Codex/Antigravity reciben automáticamente una breve [guía global del entorno Remote Dev](agent-guidance.es.md). Los defaults mecánicos, la guía global, las instrucciones más específicas del repositorio y MCP/plugins tienen responsabilidades separadas. La guía no es una frontera de seguridad y no activa `.venv` ni instala dependencias. La reconciliación automática de `run-codex` / `run-antigravity` ocurre solo antes de sesiones reales elegibles del agente; también puede reconciliarse explícitamente mediante `remote-dev-agent-guidance reconcile codex` o `remote-dev-agent-guidance reconcile antigravity`. Status y Doctor siguen siendo pasivos: no escriben estado ni imprimen instrucciones privadas.

El flujo normal de Codex es:

1. Abre el launcher de Remote Dev y después el terminal de Codex.
2. Entra en **Projects...** desde el menú de Codex.
3. Selecciona un proyecto existente o crea uno nuevo.
4. Tras seleccionar o crear correctamente el proyecto, Remote Dev vuelve al menú de Codex; comprueba la línea `Project:`.
5. Elige **Start Codex** o **Resume session (current project)**.

Antigravity usa el mismo contrato de navegación de **Projects...**: tras una acción Select/Create correcta, Remote Dev vuelve al menú de Antigravity con ese proyecto activo para que puedas elegir **Start Antigravity** o **Continue latest session (current project)**.

Las acciones Select/Create canceladas, inválidas o fallidas permanecen en **Projects...** para que puedas reintentarlas o usar Back de forma explícita. Delete también permanece en **Projects...** después de la operación para que puedas revisar o seguir gestionando los proyectos restantes.

La detección de proyectos es deliberadamente no recursiva:

- cero proyectos válidos: Start/Resume queda bloqueado hasta que exista uno;
- exactamente un proyecto válido: se selecciona automáticamente;
- varios proyectos válidos: debes elegir uno explícitamente;
- la selección activa pertenece solo a la vida del menú/tmux actual y no se guarda en un nuevo archivo de estado global.

**Create project** crea un único hijo directo vacío de `/workspace`. No ejecuta `git init`, no clona un repositorio y no contacta con servicios remotos.

**Delete project** es destructivo. Remote Dev muestra la ruta y exige escribir el nombre exacto del proyecto antes de borrar recursivamente ese directorio. Haz commit, push o copia de seguridad de lo que debas conservar. Borrar un proyecto no elimina la autenticación de Codex ni el historial de sesiones guardado en `CODEX_HOME`. Los proyectos grandes con árboles de dependencias pueden tardar en borrarse. El menú indica de inmediato que la validación y el borrado están en curso y muestra el tiempo transcurrido y el resultado al terminar. No estima un porcentaje de progreso. Ctrl+C puede dejar un proyecto parcialmente borrado y la E/S de almacenamiento puede retrasar la interrupción. No inicies otro borrado ni recrees el contenedor simplemente porque aún no ha vuelto el menú.

Los nombres se limitan a 1–128 caracteres ASCII: letras/dígitos más `.`, `_` y `-`, empezando por una letra o un dígito. Se rechazan traversal, barras, nombres con punto inicial y entradas de proyecto que sean symlinks.

## 3. Sesiones de Codex y Resume

El comportamiento siguiente se validó en TrueNAS real con Codex `0.147.0`. El selector Resume es **UI nativa de Codex**, por lo que runtimes opcionales más nuevos pueden cambiar etiquetas o teclas. Si la TUI difiere, su pie de pantalla es la fuente inmediata de verdad.

Remote Dev lanza **Resume session (current project)** con el proyecto seleccionado como directorio de trabajo explícito de Codex. En el selector probado:

- `[Cwd]` es el filtro normal y muestra sesiones cuyo cwd guardado coincide exactamente con la ruta del proyecto seleccionado;
- se conservan y pueden aparecer juntas varias sesiones con contenido real del mismo proyecto exacto;
- cambiar de proyecto en Remote Dev cambia el conjunto normal de `[Cwd]` sin borrar historial;
- una sesión recién abierta puede no tener una vista previa útil hasta contener un mensaje de usuario significativo;
- `All` elimina deliberadamente el filtro de cwd y puede mostrar sesiones creadas desde otras rutas;
- seleccionar con `All` un hilo histórico no mueve su historial al directorio del proyecto; Remote Dev sigue iniciando el proceso reanudado de Codex con el proyecto actualmente seleccionado como directorio de trabajo;
- las rutas exactas importan: dos clones o worktrees del mismo repositorio Git son ámbitos `[Cwd]` normales distintos;
- renombrar o borrar un proyecto puede dejar sesiones históricas asociadas a la ruta antigua, normalmente visibles mediante `All` y no mediante el nuevo `[Cwd]`.

Ejemplo:

```text
/workspace/pollenlevels
/workspace/remote-dev-containers
```

Si está seleccionado `pollenlevels`, `[Cwd]` muestra normalmente solo sesiones cuyo cwd guardado sea `/workspace/pollenlevels`. Cambia el proyecto de Remote Dev a `remote-dev-containers` y `[Cwd]` pasa a mostrar las sesiones de esa ruta exacta. `All` puede mostrar ambos conjuntos.

### Controles del selector Resume

Controles nativos probados en Codex `0.147.0`:

| Tecla | Comportamiento probado |
| --- | --- |
| `Tab` | Mueve el foco entre controles de la barra, como filtro/orden. |
| Izquierda / Derecha | Cambia la opción enfocada, incluido `Cwd` / `All`. |
| Arriba / Abajo | Recorre las sesiones. |
| `Enter` | Reanuda la sesión seleccionada. |
| `Esc` | Sale del selector/inicia una sesión nueva según la pantalla nativa. |
| `Ctrl+C` | Cierra el selector. |

Son controles de Codex upstream, no un protocolo de teclado propio de Remote Dev.

### Comandos nativos útiles de Codex en 0.150.0

El Codex `0.150.0` incluido añade dos mejoras útiles en la TUI. Son comportamiento upstream de Codex, no comandos propios de Remote Dev, así que un runtime opcional de Codex más nuevo puede cambiar la UI exacta.

- `/copy` abre un selector de destino para la última respuesta del asistente. Puedes copiar la respuesta completa, un bloque de código fenced individual o una cita en bloque individual. Los bloques de código se etiquetan por lenguaje, se muestra una vista previa y, al copiar un destino individual, se conservan los espacios del texto original y el Markdown de citas anidadas. Suele ser más cómodo que seleccionar texto en el terminal/navegador cuando solo necesitas un bloque de código.
- Las conversaciones sin nombre reciben ahora títulos descriptivos automáticamente. `/rename` abre un prompt de cambio de nombre editable y sugiere de forma asíncrona un título basado en la conversación sustantiva reciente; la sugerencia se rellena previamente sin sobrescribir el texto que ya hayas empezado a escribir. Un cambio de nombre manual sigue siendo autoritativo y el generador automático no lo reemplaza después.

## 4. El terminal web, tmux y el agente son capas distintas

```text
navegador / ttyd  ->  tmux  ->  TUI de Codex o shell
```

Una desconexión del navegador no significa necesariamente que la sesión de desarrollo haya terminado. Remote Dev usa tmux para que, al volver al mismo endpoint del rol, sea posible adjuntarse a la sesión de menú/tmux que siga viva.

Dentro del menú de Remote Dev:

- al salir de Codex, el control vuelve al menú cuando termina la acción interactiva;
- **Open container shell** abre una shell general y no un lanzamiento del agente;
- **Exit this tmux session** termina esa sesión tmux, en lugar de limitarse a cerrar la pestaña del navegador.

La selección del proyecto es estado del proceso menú/tmux. Una desconexión/reconexión normal del navegador al mismo tmux vivo puede conservarla. Una recreación completa del contenedor/tmux puede iniciar un proceso de menú nuevo y, por tanto, exigir seleccionar el proyecto otra vez; eso no implica que se hayan perdido los directorios de proyecto ni el historial del agente.

### Trabajar en varios proyectos con ventanas de tmux

Una ventana es otro terminal dentro del **mismo contenedor del rol en ejecución**, no otro contenedor ni un límite de aislamiento. Un panel es una subdivisión de una ventana. Cambiar de ventana deja los demás procesos en marcha. La configuración integrada habilita el ratón y conserva el prefijo estándar de tmux.

Pulsa `Ctrl+B`, suelta ambas teclas y después pulsa la tecla indicada (minúscula, sin Mayús, para los atajos con letras).

| Tecla tras el prefijo | Acción |
| --- | --- |
| `c` | Crear una ventana con una shell. |
| `w` | Listar/elegir ventanas; usa flechas y Enter. |
| `n` / `p` | Ventana siguiente / anterior. |
| `0`–`9` | Seleccionar una ventana por número. |
| `,` | Renombrar la ventana actual. |
| `%` / `"` | Dividir en paneles izquierda/derecha o arriba/abajo. |
| Flechas | Moverse entre paneles. |
| `z` | Ampliar/restaurar el panel activo. |

En escritorio, pulsar el nombre de una ventana en la barra inferior de tmux también puede seleccionarla. Por ejemplo, deja Codex trabajando en la ventana original, pulsa `Ctrl+B` y después `c`, y ejecuta:

```bash
cd /workspace
/usr/local/bin/remote-dev-menu
```

En este nuevo menú, usa **Projects...** para seleccionar explícitamente otro proyecto existente y después los ajustes habituales de permisos y las acciones Start/Resume del rol actual. Así conservas la ruta de lanzamiento existente en lugar de iniciar el CLI del proveedor directamente con opciones improvisadas. Comprueba `Project:` y el directorio de trabajo del agente antes de iniciar escrituras. Si solo necesitas una shell, cambia al directorio del proyecto deseado y ejecuta allí tus comandos. Usa `tmux list-windows` desde una shell para ver las ventanas activas. Para cerrar una ventana adicional, finaliza primero su agente o tarea y sal después de su shell. Evita la acción de salida de sesión del menú mientras haya otros trabajos activos; cerrar el último panel/ventana o terminar el servidor tmux finaliza la sesión correspondiente. Al reconectar al endpoint del rol, la ventana que esté activa puede recuperar el nombre por defecto `remote-dev`; comprueba su número y proceso en ejecución y no te fíes solo del nombre.

El trabajo en paralelo resulta útil para diferentes directorios de proyecto o una shell separada para consultas, logs o un temporizador local acotado. Las ventanas de un mismo rol comparten acceso al workspace, estado del agente, credenciales, configuración, cachés, recursos y límites de uso del proveedor. Los directorios distintos no son un sandbox de seguridad. Evita dos escritores sobre el mismo checkout Git o entorno virtual, o dos agentes integrando PR del mismo repositorio sin coordinación. Los worktrees de Git pueden separar las copias de trabajo en usos avanzados, pero comparten referencias del repositorio; coordina las fusiones y evita puertos y bases de datos de pruebas mutables compartidos. No cambies ajustes globales del agente, credenciales ni versiones del runtime, ni reinicies o recrees el contenedor del rol mientras otra ventana los necesite. Usa la separación existente entre roles si necesitas estados de Codex/Antigravity distintos. Iniciar otro contenedor es una operación separada en el host; las ventanas de tmux no necesitan un socket Docker ni permisos adicionales.

Son controles estándar de tmux; la interacción exacta depende del navegador y teclado. Consulta la [guía inicial de tmux](https://github.com/tmux/tmux/wiki/Getting-Started). Desconectar el navegador no detiene intencionadamente las ventanas activas, pero reiniciar el contenedor o tmux puede terminarlas; guarda el trabajo del proyecto y no des por hecho que los temporizadores o procesos en ejecución sobrevivirán.

### Goals largos de Codex y esperas de revisiones externas

Para una tarea larga autorizada por el mantenedor, usa el ciclo nativo de `/goal` del CLI de Codex instalado. En versiones compatibles, `/goal pause` y `/goal resume` pausan y reanudan el objetivo existente; `/status` y `/model` ayudan a consultar consumo y elegir un modelo disponible. Si cambia la sintaxis o las etiquetas, consulta la ayuda del CLI instalado. Prioriza el modelo más económico que resulte adecuado para integrar PR rutinarios, velocidad normal y un modelo más capaz para cambios sensibles o complejos. Cambiar de modelo no crea otra cuota de uso. Consulta [Goals de Codex](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex).

La cuota del revisor externo es distinta de la cuota del agente. Deja las esperas y comprobaciones externas a una shell normal, no al modelo. En este despliegue funcionaron una prueba corta controlada de reanudación y sucesivas integraciones reales de PR mediante una ventana independiente de tmux; un temporizador anterior de un solo intento no envió teclas porque no pudo comprobar que el panel estuviera libre. Es una técnica operativa opcional, no un programador incluido, una garantía de ejecución desatendida ni una función de fusión automática.

Desde una shell del **mismo servidor tmux**, inspecciona los destinos:

```bash
tmux list-panes -a -F '#{session_id} #{window_id} #{pane_id} #{pane_pid} #{pane_current_command} #{pane_current_path}'
tmux list-windows
```

Registra sesión/panel exactos, identidad real del proceso de Codex (el PID del panel puede corresponder a su shell padre), directorio de proyecto y objetivo autorizado. No copies identificadores de panel de otra sesión. Para crear una shell de espera independiente sin cambiar la ventana activa:

```bash
# session_id es el ID verificado arriba (p. ej. '$0', no un valor fijo).
tmux new-window -d -t "${session_id}:" -n review-wait
```

Selecciona la ventana de espera mediante el listado cuando lo necesites. Una shell normal puede usar `sleep` hasta un plazo registrado sin invocar a la IA. Usa preferentemente un plazo explícito en UTC y regístralo en UTC; al renovarse la cuota externa, deja un pequeño margen (nuestro valor inicial es tres minutos). Realiza comprobaciones de solo lectura y acotadas para distinguir revisión pendiente, completada, cuota agotada y error inesperado. No despiertes al modelo solo para consultar una cuenta atrás. No actives consumo de pago ni solicites repetidamente revisiones completas.

La secuencia siguiente es **manual y condicionada a comprobaciones**, no un script desatendido listo para copiar. Asigna a `pane` el ID verificado del panel original e inspecciona el estado actual antes de enviar nada:

```bash
tmux display-message -p -t "$pane" '#{session_id} #{pane_id} #{pane_pid} #{pane_in_mode}'
tmux capture-pane -p -t "$pane"
# Solo tras verificar todas las condiciones indicadas abajo:
tmux send-keys -t "$pane" -l '/goal resume'
sleep 1
# Comprueba otra vez que el campo contiene solo el texto esperado.
tmux send-keys -t "$pane" Enter
```

Los dos envíos separados importan: `-l` envía texto literal, no la tecla Enter. Confirma que el panel original pasa a ejecutar activamente el objetivo. No te fíes de una aparición antigua de «Goal stalled» en el historial visible. Antes de cada envío verifica proceso/objetivo original y proyecto actual, pie de pantalla/campo de entrada actual (vacío antes de escribir), ausencia de modo copia, tareas activas, aprobación humana pendiente, límite de cuota o intervención concurrente de usuario/temporizador. Nunca envíes teclas a un destino ambiguo ni aceptes automáticamente diálogos de aprobación. Si falla una condición, registra el motivo concreto; un estado ocupado o incierto transitorio puede volver a consultarse tras una espera acotada, no mediante inyección ciega de teclas. Detén el mecanismo ante pérdida/sustitución del proceso, cambio de objetivo, aprobación humana, renovación de cuota desconocida, caducidad o finalización del objetivo.

Si construyes una automatización local con este patrón, conserva un único proceso/bloqueo de espera por tarea autorizada y coordina las cuotas compartidas de proveedor/revisor entre repositorios. Registra plazos, intentos y resultados localmente, sin capturas completas del terminal, credenciales ni logs sensibles. Rearma solo tras confirmar el intento anterior y el estado autorizado vigente. Prueba primero una espera corta inocua y después varios ciclos reales; prueba expresamente panel ocupado, proceso sustituido, aprobación pendiente, cuota y cancelación limpia. Detén el trabajo de espera con Ctrl+C en su propia ventana y sal de esa shell al finalizar; inspecciona el ID exacto antes de cualquier comando destructivo de tmux. Cerrar/reiniciar tmux o su contenedor puede terminar el temporizador. No desactives el sandbox, lances un agente anidado para eludir límites, añadas permisos ni supongas que sobrevivirá a un reinicio. El helper local exacto y los casos límite de renovación de cuota requieren su propia verificación antes de distribuir una implementación reutilizable.

#### Notas de uso real: Goals encadenados y reanudación según cuotas

Una integración de Shift Manager del 7–8 de diciembre de 2026 utilizó una sesión tmux separada y desacoplada dentro del mismo contenedor de rol para ejecutar un proceso local de espera en Python, no otra instancia de Codex. El proceso dormía hasta un plazo UTC sin consultar al modelo. La implementación descrita utilizaba `flock` para impedir temporizadores duplicados, comprobaba panel y proceso de Codex originales, exigía un Goal paused/stalled, entrada vacía y ninguna aprobación pendiente, y enviaba `/goal resume` literalmente y Enter por separado, con un segundo de intervalo. Se comunicaron varias reanudaciones `confirmed`. Tras reanudarse, Codex continuaba el roadmap autorizado y volvía a comprobar el PR, en lugar de tratar el fin de una espera como aprobación para fusionar.

El helper local admitía un instante Unix explícito o `--quota NUMERO_PR` para la espera de CodeRabbit más tres minutos. El procedimiento registrado elegía el plazo de renovación conocido más tardío entre Codex y el revisor; si alguno es desconocido, detenerse para revisión del operador. `gh event listen` devolvió HTTP 403 (suscripciones a eventos desactivadas); se utilizó una espera acotada con `gh pr checks --watch` para CI, no como evidencia de finalización de CodeRabbit. No solicitar revisiones repetidamente ni eludir límites del proveedor.

El 8 de diciembre, el revisor comunicó una espera de 26 minutos y Codex indicó la renovación de su cuota semanal el 11 de diciembre a las 19:52 UTC. Se programó un único temporizador para las 19:55 UTC del 11 de diciembre. Posteriormente el operador detuvo los temporizadores y pausó el Goal; la reanudación programada tras la renovación semanal **no se probó**. Véanse el [checkpoint de CI/revisión](https://github.com/eXPerience83/shift-manager/issues/147#issuecomment-7511906849) y el [checkpoint de coordinación de cuotas](https://github.com/eXPerience83/shift-manager/issues/147#issuecomment-7526723068).

El script temporal original aún no se ha recuperado para revisar su código. Son observaciones operativas históricas, no un helper distribuido ni auditado independientemente. No reutilizar la ruta, PID o identificadores de panel del temporizador anterior. Antes de plantear un helper genérico, recuperar el código real y los registros anonimizados, verificar la identidad exacta del Goal y la semántica de cancelación (incluida la pausa voluntaria), validar las comprobaciones previas a ambos envíos y la confirmación, y probar paneles ocupados/sustituidos, cuotas desconocidas, intervención humana, contención del bloqueo y terminación de tmux/contenedor. Una cancelación voluntaria debe revocar la autorización programada; el estado paused por sí solo no es consentimiento para reanudar. No se presupone rearme automático tras reinicio, aprobación automática ni fusión automática. Mantener el procedimiento manual anterior como guía soportada hasta disponer de una implementación separada y revisada.

### `/copy` nativo de Codex y trabajo restante de portapapeles/móvil

El asset de compatibilidad de Remote Dev para ttyd 1.7.7 procesa actualizaciones OSC 52 acotadas y de solo escritura. En Codex, ejecuta `/copy`, elige la respuesta completa o uno de los bloques de código ofrecidos y pulsa `Enter`; en los clientes compatibles, el texto seleccionado llega directamente al portapapeles del dispositivo sin otro botón de Remote Dev. El texto permanece en el cliente, no se admiten solicitudes de lectura del portapapeles y se mantiene el límite normal `set-clipboard external` de tmux.

La comprobación definitiva es pegar el texto exacto en una aplicación fuera del navegador. Esta ruta se ha demostrado en Firefox/Windows sobre el despliegue HTTP normal; la matriz más amplia de navegadores/móviles y la UX de selección siguen en #91. HTTP sin cifrar no protege el tráfico del terminal ttyd: un observador en esa ruta puede ver el tráfico del terminal, incluidos los payloads OSC 52, y un atacante activo puede modificarlo. Usa HTTP sólo en una LAN privada de confianza o un túnel protegido; HTTPS es preferible cuando esté disponible. Es una propiedad de toda la conexión HTTP del terminal ttyd, no un riesgo exclusivo de `/copy`. El asset de compatibilidad está ligado deliberadamente a ttyd 1.7.7 y debe reevaluarse en #174 antes de cualquier actualización de ttyd.

Para selección, pegado y comportamiento móvil fuera del `/copy` nativo de Codex, siguen aplicándose las observaciones provisionales recogidas en [#87](https://github.com/eXPerience83/remote-dev-containers/issues/87):

- `Ctrl+V` puede ser consumido por la TUI activa; `Ctrl+Shift+V` funcionó para pegar en el entorno de escritorio probado;
- con el manejo de ratón de tmux/TUI, mantén `Shift` al arrastrar para hacer selección normal de texto del navegador/xterm en el camino de escritorio probado;
- el atajo final de copia depende hoy de navegador/SO/distribución de teclado; Firefox puede reservar `Ctrl+Shift+C` para las herramientas de desarrollo;
- una prueba con distribución española copió mediante `Ctrl+AltGr+C`, pero es solo una observación, **no** el contrato de atajo de Remote Dev;
- en Android puede hacer falta temporalmente un teclado que exponga teclas de terminal como `Esc` y `Ctrl`.

No desactives globalmente el ratón de tmux ni añadas puentes gráficos/portapapeles del host dentro del contenedor como solución.

## 5. Verificar instrucciones del proyecto (`AGENTS.md`)

Remote Dev no interpreta ni gestiona el `AGENTS.md` del repositorio. Inicia Codex dentro del proyecto seleccionado para que Codex realice su detección upstream normal de instrucciones.

En Codex `0.147.0` probado, la comprobación más útil es la pantalla nativa `/status`:

1. Selecciona el proyecto de Remote Dev previsto.
2. Inicia Codex.
3. Ejecuta `/status`.
4. Comprueba `Directory: /workspace/<proyecto>`.
5. Comprueba la entrada `Agents.md:` esperada, por ejemplo `Agents.md: AGENTS.md` para un archivo en la raíz.

No copies el contenido privado de `AGENTS.md` a diagnósticos solo para demostrar que cargó. Las filas de directorio y fuentes de instrucciones de `/status` son mejor evidencia que preguntar al modelo cómo recibió las instrucciones.

## 6. Herramientas y entornos propios del proyecto

Las herramientas proporcionadas por Remote Dev están disponibles directamente mediante el PATH normal del rol. Los entornos y toolchains declarados por el proyecto se usan explícitamente cuando son necesarios y tienen prioridad para la corrección de ese proyecto. Remote Dev no autoactiva entornos de proyecto ni modifica la toolchain global para satisfacer un repositorio.

Usa `python` global cuando el runtime predeterminado de la imagen cubra la tarea. Usa `.venv/bin/python -m pytest` (o el módulo indicado por el repositorio) cuando el proyecto requiera su propio entorno. La activación explícita opcional con `source .venv/bin/activate` lo selecciona para esa shell y sus procesos hijos; las otras sesiones conservan su propia selección. Usa `uv run ...` solo cuando sea el flujo del repositorio, y `npm test` / `npm run ...` para dependencias y ejecutables locales de proyectos Node.

La mera presencia de `.venv` o `venv` no cambia el `python` global. `.env` suele ser un fichero de variables de entorno, no un entorno Python, y Remote Dev no lo carga automáticamente. Metadatos Python como `pyproject.toml` no implican que uv gestione el proyecto; `package.json` por sí solo no añade `node_modules/.bin` al PATH. No hay búsqueda ascendente de herramientas locales ni reescritura del PATH por agente.

Mantén las dependencias en el entorno seleccionado del proyecto: `pip install` global y `npm install -g` no son fallbacks para pytest, Ruff, mypy, pre-commit, ESLint, TypeScript u otras dependencias ausentes del repositorio. `uv tool install` bajo el `UV_TOOL_DIR` existente sigue siendo estado de tooling de desarrollo escribible, no parte del baseline inmutable ni un almacén confiable/persistente de toolchains de proyecto (#180). Consulta la [matriz de herramientas](tool-matrix.md) para el inventario público canónico, los comandos específicos de rol y los componentes internos.

La imagen inmutable proporciona la toolchain predeterminada de Python/Node/uv mediante los shims de mise. Python 3.14 sigue siendo predeterminado; Python 3.15 está disponible para proyectos explícitamente compatibles. Los comandos aislados incluidos Ruff, pytest y pre-commit usan Python administrativo 3.14 independientemente del Python del proyecto. Consulta [Python dual](python-dual-runtime.es.md) y [herramientas de validación](universal-validation-tools.es.md). Las declaraciones normales de versiones del repositorio seleccionan una versión instalada; si falta, fallan claramente. Los defaults de imagen `MISE_NOT_FOUND_AUTO_INSTALL=false` y `MISE_NOT_FOUND_SYSTEM_FALLBACK=false` impiden la instalación por not-found y el fallback silencioso a otro ejecutable. Los `[settings]` del proyecto no pueden sobrescribir estos defaults de entorno.

Las acciones explícitas de mise siguen disponibles: `auto_install` y `exec_auto_install` conservan sus defaults upstream. Una declaración confiada como `python = { version = "3.12.1", lazy = true }` solicita explícitamente la instalación al primer uso; queda fuera del comportamiento not-found desactivado y no hace escribible el store inmutable ni proporciona toolchains adicionales soportadas. Remote Dev no autoactiva los entornos `.venv` del proyecto.

Para inspeccionar la selección del proyecto actual, usa `mise config`, `mise ls --current` y `mise which python` (o `node`/`uv`); la configuración ejecutable del proyecto sigue sujeta al trust de mise. `remote-dev-base-verify` comprueba la base de la imagen desde `/`, independientemente del directorio de proyecto desde el que se invoque.

El proyecto es dueño de su lock de dependencias y de su entorno. Un `.venv` de Python creado debajo de `/workspace/<proyecto>` vive en ese workspace persistente. Que `.venv` esté ignorado por Git depende del propio repositorio y debe definirlo ese proyecto.

`uv sync` realiza por defecto una sincronización exacta. Si un repositorio separa herramientas en grupos de dependencias, sincronizar solo un grupo puede eliminar paquetes que pertenezcan únicamente a otro grupo. Es comportamiento normal del entorno del proyecto, no una señal de que Remote Dev haya perdido paquetes al recrear el contenedor.

Un ejemplo real validado es `pollenlevels`, donde Ruff está fijado únicamente en el grupo `lint` y el proyecto usa `default-groups = []`. La secuencia definida por ese repositorio es:

```bash
uv lock --check
uv sync --locked --only-group lint
uv run --locked --no-sync ruff check .
uv run --locked --no-sync ruff format --check .
```

`--no-sync` impide deliberadamente reparar/instalar dependencias que falten. Si una tarea prohíbe explícitamente instalaciones o red, el agente debe informar de que falta la herramienta del proyecto en lugar de ejecutar `uv sync` silenciosamente.

Sigue siempre el `AGENTS.md`, lockfile y comandos CI del repositorio seleccionado; no copies el ejemplo de `pollenlevels` sin comprobar el proyecto actual.

## 7. Qué persiste

Remote Dev separa el estado persistente por función:

- los directorios de proyecto persisten mediante el bind mount privado de workspace del rol;
- la autenticación, configuración e historial de sesiones de Codex persisten en el mount privado de estado de agente de Codex;
- GitHub CLI, Git y SSH tienen mounts persistentes privados separados por rol;
- las decisiones trust/ignore de mise persisten en un mount de estado mise privado separado por rol;
- Chromium instalado explícitamente persiste en `state/<rol>/browser`, separado de credenciales y workspace;
- un runtime opcional admitido de Codex tiene su propio estado de runtime privado de Codex;
- los archivos temporales normales y las cachés de uv/npm/pip persisten bajo el árbol privado del rol `/workspace/.remote-dev-tmp`;
- la selección activa de proyecto es únicamente estado del proceso menú/tmux actual.

El sistema de archivos raíz del contenedor es de solo lectura. `/tmp` y `/run` siguen siendo tmpfs privados y acotados; `/tmp` también usa `noexec`. Las sesiones normales de Codex y Antigravity fijan `TMPDIR`, `TMP`, `TEMP` y las variables de caché de uv/npm/pip en hijos fijos de `/workspace/.remote-dev-tmp`, de modo que las cargas de desarrollo potencialmente grandes usan el workspace privado respaldado por disco. Este directorio oculto no es un proyecto y es scratch no confiable, nunca staging confiable de actualización, admisión, publicación o credenciales. Para limpiarlo, detén el servicio del rol, borra `.remote-dev-tmp` de su workspace en el host y reinicia; el arranque recrea de forma segura los directorios fijos. No guardes credenciales, configuración ni trabajo de proyecto en el scratch ni en los tmpfs transitorios.

Usa `$TMPDIR` heredado para temporales ejecutables de desarrollo. `UV_CACHE_DIR=/workspace/.remote-dev-tmp/uv-cache` aloja la caché desechable de uv, incluidos los entornos de `uvx`; `UV_TOOL_DIR=/workspace/.remote-dev-tmp/uv-tools` aloja el estado de herramientas gestionadas por uv. El uso normal de `uvx` no requiere `UV_TOOL_DIR` y no hace falta inventar `UV_TOOL_DIR=/tmp/...`. `TMPDIR`, `TMP` y `TEMP` apuntan a `/workspace/.remote-dev-tmp/tmp`; las cachés de npm y pip usan los directorios hermanos `npm-cache` y `pip-cache`. Estas rutas pertenecen al workspace privado de cada rol, respaldado por disco. `/tmp` sigue limitado a 512 MiB con `noexec,nosuid,nodev`. Este scratch no es el futuro store de toolchains bajo demanda (#180); las rutas de ejecutables y `PATH` no cambian.

Para crear un directorio temporal de desarrollo ad-hoc y único, usa:

```bash
mktemp -d "$TMPDIR/remote-dev-XXXXXX"
```

`/workspace/.remote-dev-tmp` está respaldado por disco y puede sobrevivir a recreaciones normales del contenedor, incluidos los temporales dejados por sesiones interrumpidas. Remote Dev no limpia automáticamente su contenido de forma recursiva. Elimina únicamente tus propias rutas temporales tras usarlas; para limpiar todo el árbol, sigue el procedimiento anterior con el servicio detenido.

Las sesiones normales de Codex y Antigravity también fijan `PRE_COMMIT_HOME=/workspace/.remote-dev-tmp/pre-commit-cache` para las cachés y entornos de hooks de pre-commit usados por el proyecto. La imagen incluye una CLI `pre-commit` fijada para comprobaciones básicas; los entornos de hooks específicos siguen perteneciendo al proyecto. Launcher no recibe defaults de scratch de desarrollo. Remote Dev no fija globalmente `XDG_CACHE_HOME`, `XDG_STATE_HOME`, `XDG_CONFIG_HOME` ni `XDG_DATA_HOME`, ni redirige `HOME` globalmente. El almacenamiento de mise se separa por función:

- datos/caché inmutables de imagen: `MISE_DATA_DIR=/opt/remote-dev/mise` y `MISE_CACHE_DIR=/opt/remote-dev/mise-cache`;
- estado/trust persistente privado por rol: host `state/codex/mise` o `state/antigravity/mise` montado en la ruta nativa `/root/.local/state/mise`;
- temporales de desarrollo/cachés de paquetes: `/workspace/.remote-dev-tmp/...`.

El estado trust de mise sobrevive a la recreación con el mismo estado del rol. Codex y Antigravity nunca lo comparten; launcher no lo recibe. No es scratch y el procedimiento de limpieza de scratch no lo elimina. Remote Dev no confía automáticamente proyectos: `mise trust` sigue siendo una acción explícita. No hace falta sobrescribir `MISE_STATE_DIR`.

Antes de recrear un despliegue existente con los nuevos binds, vuelve a ejecutar `scripts/init-data-layout.py` contra su raíz de datos en el host (con `--include-antigravity` cuando esté habilitado). Las nuevas hojas mise empiezan con `0700`; el inicializador conserva los directorios preexistentes del operador y sus permisos/contenido.

Antes de usar el Compose experimental propuesto, ejecuta el preflight en cualquier host compatible y la auditoría ACL solo en TrueNAS. La nueva imagen experimental no incluye Chromium. Los montajes son `0755`; instala desde el menú compartido cuando se haya aceptado la migración. No se copia ni descarga al arrancar. Consulta [navegador](browser-automation.es.md).

Recrear el contenedor con los mismos mounts revisados debería conservar los directorios de proyecto y el estado del agente aunque arranque un proceso nuevo. Si se borra un proyecto, el historial de Codex puede seguir conteniendo sesiones de la ruta antigua porque ese historial no estaba almacenado en el checkout eliminado.

### Intercambio opcional de archivos

Exchange está desactivado por defecto. Al habilitarlo en un sistema de archivos dedicado, `/exchange` es una carpeta de entrega y recogida accesible desde los agentes habilitados y, opcionalmente, Windows mediante SMB nativo de TrueNAS. No se monta en el launcher. Por ejemplo, copia un archivo de entrada en el recurso SMB, pide a Codex que lea `/exchange/input.txt` como datos y guarde el resultado en `/exchange/result.txt`; recógelo desde Windows o el otro agente. Todas las partes autorizadas pueden modificar o borrar archivos compartidos. Trata contenidos y enlaces como no confiables; no guardes allí credenciales, instrucciones confiables, repositorios ni herramientas ejecutables. Consulta [Exchange](exchange.es.md) para configuración exacta y uso seguro.

## 8. Antigravity: límite documental actual

Antigravity continúa siendo experimental. El comportamiento común que es seguro documentar con la implementación actual de Remote Dev incluye el contrato de proyecto/conversación y el contrato de modos de aprobación de Remote Dev:

- el rol Antigravity tiene su propio `/workspace` y estado privados;
- selecciona un proyecto concreto de Remote Dev antes de Start/Continue;
- Remote Dev inicia todas las acciones de Antigravity desde el cwd del proyecto seleccionado;
- **Start Antigravity** abre la TUI normal; usa `/resume` dentro de ella para explorar/reanudar conversaciones anteriores mediante el selector nativo de Google;
- **Continue latest Antigravity conversation** pasa el flag `--continue` soportado por el proveedor y pide a Antigravity cargar la conversación más reciente asociada a ese workspace;
- Remote Dev no expone una acción separada para explorar conversaciones ni interpreta el almacenamiento/caché de Antigravity para construir un selector alternativo;
- `autonomous` es el modo de aprobación predeterminado de Remote Dev y añade el bypass por lanzamiento `--dangerously-skip-permissions` validado con Antigravity CLI 1.1.28;
- `guarded` omite ese bypass y mantiene activo el motor de permisos del proveedor; `request-review` y `strict` son los presets soportados y las reglas finas `allow/ask/deny` siguen siendo gestionadas por el usuario;
- **Approval settings...** permite elegir Autonomous/Guarded para el siguiente Start o Continue y seleccionar explícitamente el preset persistente `toolPermission` de Guarded;
- el modo de aprobación modifica únicamente el comportamiento de confirmación; no habilita el sandbox de terminal anidado de Antigravity ni amplía el contenedor exterior endurecido.

Google documenta que `--continue` puede caer en una sesión nueva cuando la caché del workspace no contiene una conversación previa válida. El selector `/resume` dentro de la TUI sigue siendo la vía correcta cuando necesitas elegir entre varias conversaciones o conversaciones anteriores.

La evidencia real del comportamiento de aprobación corresponde exactamente a Antigravity CLI 1.1.28. Un runtime oficial compatible más nuevo puede admitirse como review-pending según #96 sin ampliar esa afirmación exacta de comportamiento; los cambios materiales del proveedor deben revalidarse.

**No** extrapoles a Antigravity el filtrado de sesiones, visibilidad de previews, reasociación hilo/ruta ni semántica de persistencia de Codex. La evidencia real de proyectos/sesiones y ciclo de vida en TrueNAS está registrada en #131/#29/#106, mientras que la evidencia y el contrato de aceptación de los modos de aprobación están registrados en #159.

## 9. Resolución rápida de problemas

### `No sessions yet` después de cambiar de proyecto

Comprueba el filtro del selector de Codex. `[Cwd]` está acotado a la ruta exacta; el proyecto seleccionado puede no tener sesiones aunque otro proyecto sí.

### Una sesión aparece en `All` pero no en `[Cwd]`

Su cwd guardado no coincide con la ruta exacta del proyecto actual. Es normal para otros proyectos, worktrees, rutas renombradas y directorios históricos.

### Dos clones del mismo repositorio muestran sesiones distintas

El filtro normal probado de Codex usa el cwd exacto, no la identidad del remoto Git. Clones/worktrees con rutas distintas son ámbitos `[Cwd]` distintos.

### El proyecto se renombró o se borró

El checkout del proyecto y el historial de sesiones de Codex son estados separados. El historial de la ruta antigua puede seguir visible mediante `All`; crea/selecciona el proyecto actual correcto en lugar de asumir que el historial se movió.

### Una shell se abre en `/workspace`

Es lo esperado para el modo shell general. Start/Resume del agente selecciona un `/workspace/<proyecto>` concreto; la shell es intencionadamente una shell de operador en la raíz que agrupa proyectos.

### Se desconectó el navegador

Vuelve a entrar al mismo endpoint del rol antes de asumir que tmux terminó. Cerrar una pestaña/perder red es distinto de usar **Exit this tmux session** o recrear el contenedor/proceso tmux.

### Copiar/pegar o las teclas de Android resultan incómodas

Usa la guía provisional anterior y [#87](https://github.com/eXPerience83/remote-dev-containers/issues/87). #90 y #91 son los issues de la futura experiencia soportada de teclas móviles y copia de selección.

## Documentación relacionada

- [README en español](../README.es.md) — instalación, resumen de arquitectura y advertencias.
- [Actualizaciones del runtime de Codex](codex-runtime-updates.es.md) — admisión y fallback del runtime oficial opcional.
- [Context7 para Codex](context7-codex.es.md) — integración MCP alojada opcional.
- [Modos de aprobación de Antigravity](antigravity-approval-modes.es.md) — comportamiento autonomous/guarded, presets del proveedor y diagnósticos.
- [Admisión del runtime de Antigravity](antigravity-runtime-admission.es.md) — instalación/actualización explícitas y modelo de integridad review-pending.
- [Seguridad](security.md) — límite de aislamiento soportado en el contenedor exterior.
- [Canales de release](releases.es.md) — `dev`, `edge`, `stable` y rollback.
- [Matriz de herramientas](tool-matrix.md) — herramientas incluidas en la imagen frente a tooling que pertenece al proyecto.
