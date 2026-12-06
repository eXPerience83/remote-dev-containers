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
