# Canales de publicación de imágenes

Versión inglesa: [`releases.md`](releases.md)

Remote Dev utiliza un único paquete runtime canónico:

```text
ghcr.io/experience83/remote-dev
```

Consulta las [fuentes y avisos](../third_party/README.md#obtaining-third-party-source-files)
del digest que descargues. Mantén las instrucciones públicas junto a la descarga
y registra el índice, el manifiesto ejecutable y los cambios de materiales de cada entrega.

El orden permanente de madurez es:

```text
dev -> edge -> stable = latest
```

Estos conceptos permanecen separados de la identidad legible del build y de la procedencia inmutable. La primera estable v0.2.0 se publicó el 5/11/2026, seguida de v0.3.0 el 22/11/2026 (alcance y aceptación en #346). La estable v0.3.1 se publicó el 24/11/2026 como actualización de mantenimiento y seguridad seguida en #377. Preparar el código **no** publica una imagen ni mueve `stable`/`latest`. Edge conserva su identidad fechada.

Para nuevas estables, utiliza el workflow Release Stable AMD64 descrito más abajo, lanzado por el propietario con la versión exacta revisada que coincida con `versions.env`. El publicador #380 permite publicar con autorización expresa del propietario tras los controles de solo lectura y aceptación; dry run es opcional y está desmarcado por defecto. El workflow histórico está retirado en su ruta original y se ha revisado el inventario administrativo en [#380](https://github.com/eXPerience83/remote-dev-containers/issues/380); conserva y vuelve a comprobar esos controles antes de publicar. Antes de crear un tag de release, verifica las reglas efectivas de inmutabilidad de tags `v*` y todos los escritores GHCR autorizados; no relances publicadores obsoletos. Hasta la publicación autorizada, conserva los últimos índices OCI estables. La promoción no es atómica: un fallo parcial exige inventariar y reconciliar los seis alias. Utiliza `edge`/`edge-amd64` solo para pruebas experimentales.

## Capas de identidad

De la identidad más fuerte para reproducir a la etiqueta más orientada a personas:

1. **Digest OCI** — `@sha256:<digest>` identifica exactamente el objeto inmutable del registro y es la referencia más fuerte para rollback/reproducción.
2. **Revisión completa del código fuente** — el SHA completo del commit Git identifica el árbol de código. Las revisiones publicadas de `main` también reciben tags `sha-<full-sha>`.
3. **Identidad de build/release** — edge usa `edge-YYYY.MM.DD-<7-char-sha>`; stable usa `vMAJOR.MINOR.PATCH` exacto; los candidatos de PR publicados explícitamente conservan una identidad específica del candidato.
4. **Canal** — `dev`, `edge` o `stable` es el puntero mutable de madurez. `latest` es siempre un alias de `stable`.

La fecha de una identidad edge corresponde a la fecha UTC de publicación. Nunca se trata como evidencia más fuerte que el SHA completo o el digest OCI.

Los diagnósticos muestran por separado identidad de build y canal, por ejemplo:

```text
Image version: edge-2026.09.04-22a3bda
Channel: edge
Source revision: 22a3bda...<SHA completo>
```

## Contrato canónico de tags

| Tag/referencia | Fuente | Movimiento | Uso previsto |
| --- | --- | --- | --- |
| `dev` / `dev-amd64` | Un HEAD de PR revisado y autorizado explícitamente por el propietario | Mutable solo tras superar el gate de publicación de candidato | Pruebas TrueNAS/desarrollo antes del merge |
| `edge` / `edge-amd64` | `main` integrado | Mutable después de una publicación edge correcta | Despliegue experimental normal |
| `stable` / `stable-amd64` | Última release SemVer estable explícita | Mutable solo al publicar una estable posterior | Despliegue estable cuando exista |
| `latest` | Exactamente el mismo digest que `stable` | Se mueve solo con `stable` | Alias convencional de estable |
| `vMAJOR.MINOR.PATCH` | Tag exacto de release estable | Direccionado por versión | Release estable con nombre |
| `candidate-pr-<PR>-<short-sha>` | Un candidato de PR publicado explícitamente | Específico del candidato | Revisión/auditoría |
| `sha-<full-sha>` | Una revisión publicada de `main` | Direccionado por fuente | Auditoría de una revisión integrada |
| `@sha256:<digest>` | Manifest OCI exacto | Inmutable | Validación/reproducción/rollback exactos |

`latest` es siempre un alias de `stable`; nunca debe apuntar a `dev` ni a `edge`.

Mientras no exista publicación runtime multi-arquitectura, los tags genéricos de canal y sus variantes `*-amd64` resuelven al build AMD64. Se mantienen recomendados `dev-amd64`, `edge-amd64` y el futuro `stable-amd64` para que una ampliación de arquitecturas sea explícita.

## Dev — candidato revisado antes del merge

Un push normal de PR o una ejecución de CI no puede mover `dev`.

La ruta soportada de publicación de candidato requiere un comando del propietario en un PR abierto contra `main`:

```text
/publish-candidate <full-40-character-head-sha>
```

El workflow verifica que el SHA siga siendo el HEAD exacto del PR y pertenezca a este repositorio, construye y hace smoke-test de esa fuente exacta, realiza comprobaciones independientes de identidad del artefacto y el gate de vulnerabilidades, y únicamente entonces promociona el digest verificado a:

```text
ghcr.io/experience83/remote-dev:dev
ghcr.io/experience83/remote-dev:dev-amd64
```

Se conserva además el tag específico de auditoría del candidato. La promoción mutable de `dev` está serializada para impedir carreras entre dos candidatos.

Para pruebas temporales de candidato en TrueNAS:

```dotenv
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:dev-amd64
```

Tras fusionar el cambio revisado, comprueba la revisión de `edge-amd64` antes de cambiar de imagen. Hasta publicar un nuevo Edge, el alias apunta a la última promoción correcta.

## Edge — main integrado

`edge` es el canal público experimental integrado de `main`.

El propietario ejecuta **Publish edge AMD64** manualmente desde `main` tras la CI. Las fusiones y los escaneos semanales no publican imágenes. Para desarrollo, utiliza builds locales o Build AMD64. Antes de Stable, ejecuta Edge sobre el commit exacto de la versión y registra la aceptación del digest publicado.

Una publicación edge correcta embebe:

```text
edge-YYYY.MM.DD-<7-char-sha>
Channel: edge
```

y promociona el digest exacto ya escaneado a:

```text
ghcr.io/experience83/remote-dev:edge
ghcr.io/experience83/remote-dev:edge-amd64
ghcr.io/experience83/remote-dev:sha-<full-main-sha>
```

La cadena con fecha es una identidad embebida del build, no un tag SemVer ni un sustituto del SHA completo o del digest.

El selector de despliegue normal actual es:

```dotenv
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:edge-amd64
```

Todos los roles habilitados del stack utilizan la misma referencia de imagen prevista. El launcher sigue siendo navegación sin contraseña; el estado mutable de runtime de Codex/Antigravity continúa siendo privado por rol y no se considera parte implícita del digest de la imagen edge.

## Procedencia automatizada del changelog

`CHANGELOG.md` es un changelog de releases estables, no una sección de primer nivel por cada build de CI. `## [Unreleased]` acumula cambios revisados hasta preparar una release SemVer estable.

Dos propietarios de automatización acotados pueden modificar subsecciones machine-owned dentro de `Unreleased`:

### Actualizaciones upstream agrupadas

`.github/workflows/check-upstream.yml` es propietario de pines de runtime/herramientas agrupados como Codex CLI, GitHub CLI, ttyd, mise, uv, las seis CLI de validación PR2 y las líneas seleccionadas de Python/Node/npm.

Cuando cambian realmente versiones de componentes, el mismo PR de revisión actualiza el área acotada `### Automated upstream refreshes` utilizando los valores antiguos/nuevos del repositorio. El ruido exclusivo de checksums no inventa una falsa actualización de aplicación. Repetir la ejecución contra la misma base es determinista y la automatización nunca hace auto-merge.

### Actualizaciones de imagen de Renovate

Renovate tiene un límite de propiedad separado.

- Los cambios de tag/digest de Ubuntu LTS alteran materialmente la imagen runtime producida y por tanto actualizan el área acotada `### Renovate image refreshes`.
- El ancla oculta de estado Ubuntu debe coincidir con la versión/digest comprometidos en `versions.env` e `images/base/Dockerfile`.
- El reemplazo de Renovate deriva la identidad visible anterior -> nueva a partir del tag Ubuntu y digest inmutable actuales/propuestos, y avanza el ancla en el mismo PR agrupado `Ubuntu LTS base`.
- Recrear el mismo PR de Renovate desde la misma base reproduce la misma salida; una actualización Ubuntu posterior ya fusionada añade un nuevo delta machine-owned sin sobrescribir entradas previas ni texto humano.
- Los cambios exclusivos de SHA de GitHub Actions y el frontend fijado del Dockerfile siguen siendo mantenimiento de CI/build y **no** se presentan como actualizaciones de aplicaciones incluidas en runtime.
- Renovate continúa con `automerge: false`.

El validador del repositorio obliga offline ambos límites de automatización. El texto humano del changelog fuera de sus marcadores explícitos no es objetivo de automatización.

## Beta aceptada → primera estable v0.2.0

**Alcance previsto de v0.2.0:** núcleo AMD64 validado para un solo usuario en red privada, con Codex integrado y estado persistente. Será la primera imagen del canal estable dentro de 0.x, sin prometer compatibilidad de API propia de 1.0. Antigravity continúa siendo opcional y experimental, y la versión 0.2.0 no implica exposición pública a Internet, aislamiento multiusuario, ejecución ARM64 ni retirada automática de alias compatibles.

La fase histórica `0.2.0-beta.1` fue una aceptación local, no una prerelease SemVer de GitHub ni una etiqueta beta de GHCR. Las pruebas reales de TrueNAS sobre herramientas, roles y persistencia quedaron registradas en #121, ya cerrado. El corte de código `0.2.0` no mueve por sí solo los canales; el publicador solo admite tags estables exactos `vMAJOR.MINOR.PATCH` en un commit revisado de main y exige construcción, análisis de seguridad y verificación de digest independientes.

1. Congela el `main` de prueba después de integrar los PR previstos **actualizados/rebasados a su base y verificados con CI en su SHA exacto**, siguiendo `AGENTS.md`. No confundas verde de CI en una rama antigua con la validación de la combinación.
2. Exige Build AMD64 y Publish edge AMD64 correctos **en la misma revisión**; registra el SHA completo, el digest OCI exacto publicado de `ghcr.io/experience83/remote-dev`, la identidad `edge-YYYY.MM.DD-<sha>` y los informes de notices, SBOM y Trivy de ese candidato. El tag mutable `edge` por sí solo no identifica la beta probada.
3. Guarda digest anterior y configuración del Custom App antes de cambiar nada. En TrueNAS despliega los tres roles habilitados con **el mismo** `REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev@sha256:<digest>`, sin recrear datasets, cambiar ACL, ampliar capacidades ni usar montajes generales.
4. Ejecuta las pruebas herméticas de las seis CLI con `scripts/test-validation-tools.sh` de la misma revisión, sin red ni capacidades DAC; exige `remote-dev-base-verify`, notices, 53 comandos, Python 3.14 por defecto y 3.15 opcional con resolución de proyecto correcta. No declares aprobado un paso que requiera `CAP_DAC_READ_SEARCH`.
5. Comprueba autenticación web, navegación del launcher, aislamiento de roles, Codex Start/Resume, Antigravity experimental si está habilitado, persistencia y conversaciones reales tras stop/start/recreación; nunca publiques tokens ni nombres de sesiones.
6. Documenta los resultados verificables en #121 y actualiza #31, distinguiendo pendientes reales de mejoras futuras. Corrige cualquier regresión mediante PR nuevo, actualizado a `main` y con CI propio; repite la aceptación de la nueva revisión/digest.
7. **Corte estable:** una vez aceptadas las pruebas funcionales reales de TrueNAS y revisados los demás controles, fija `BASE_VERSION` y ambos Dockerfile en `0.2.0` mediante una PR revisada (fusionada en #307), prepara el changelog fechado, exige CI del SHA exacto y fusiona en main. Para futuras releases, obtén evidencia Edge nueva del SHA final y la aceptación del despliegue aplicable antes de lanzar el publicador que crea el tag protegido. El corte histórico usó `v0.2.0`; el publicador rechaza cualquier tag distinto de `v${BASE_VERSION}` según el `versions.env` de la revisión, y el workflow estable construirá y analizará su candidato y promocionará el mismo digest verificado a `v0.2.0`, `stable`, `stable-amd64` y `latest`.

## Stable y latest

La publicación estable exige un tag exacto `vMAJOR.MINOR.PATCH` que coincida
con `versions.env` en el commit actual revisado de `main`. Edge y Stable pueden
compartir un SHA, pero construyen candidatos distintos con su versión y canal.

### Workflow de release lanzado por el propietario (#380)

**Publicación manual.** La transición administrativa está registrada en #380.
Dry run es opcional (desmarcado por defecto) y no crea tags ni publica imágenes o releases.
El lanzamiento nuevo del propietario, tras la aceptación y resolución de riesgos
residuales, solicita la publicación. No utilices el publicador histórico para sortearlo.

Cuando el workflow esté en `main` de confianza y el corte de release haya
superado el checklist inferior, utiliza **Actions → Release Stable AMD64 →
Run workflow**, en la rama `main`:

| Entrada | Valor |
| --- | --- |
| `release_ref` | Rama, tag o SHA completo opcional que resuelva al `main` actual revisado. Vacío: `main` actual. |
| `dry_run` | Desmarcado: promocionar las imágenes Stable y preparar el borrador tras superar los controles. Marcado: solo validación en lectura. |

El workflow obtiene automáticamente el tag de `BASE_VERSION`, el SHA del lanzamiento
sobre `main` y el índice Edge del comprobante de promoción verificado. Registra los
valores en el resumen de ejecución. No hay que copiar identificadores ni crear tags a mano.

El propietario debe registrar la aceptación real del despliegue por separado;
resolver el digest automáticamente no demuestra pruebas en TrueNAS. Un cambio
revisado solo de publicador o documentación puede reutilizar la evidencia funcional
anterior con aprobación del propietario, registrando aparte el SHA/digest probado. Las últimas ejecuciones
Build, Edge y CodeQL del SHA exacto de main deben superar todos los jobs
requeridos. Edge sube un pequeño artefacto `edge-promotion-receipt-<attempt>`
tras completar la promoción y releer el registro, con el SHA, ejecución/intento
y digests de los índices base/runtime. Stable verifica el comprobante y ambos tags
`sha-<full-sha>` del registro y fija el digest runtime para los siguientes jobs. Si no
hay comprobante, ha caducado, hay una ejecución Edge posterior pendiente o
fallida, o cambia el digest resuelto durante la ejecución, detenerse; obtener evidencia
válida nueva y un nuevo lanzamiento autorizado. No
sustituirlo por el tag mutable `edge` actual. Este requisito de vigencia se
aplica hasta la última comprobación previa a la promoción, no después de
promocionar Stable correctamente.

Dry run utiliza acceso de GitHub e inspección autenticada de GHCR en solo
lectura; no construye ni publica imágenes, crea referencias o modifica releases.
Comprueba el ruleset activo que protege modificación/borrado y permite tags nuevos,
verifica el ZIP de evidencia Edge por ID de artefacto, metadatos de ejecución
y SHA-256, y rechaza releases existentes visibles, alias de versión ya publicados,
versiones anteriores o alias Stable incoherentes antes de publicar Stable.
Las releases en borrador pueden no ser visibles al token de solo lectura;
su comprobación queda pendiente hasta el control de duplicados con escritura de contenidos.
Se exige un lanzamiento nuevo del propietario; se rechazan reejecuciones del
workflow y SHA de main obsoletos.

Tras la aceptación, el propietario lanza el publicador. Su secuencia protegida es:
validación en solo lectura; comprobación de releases duplicadas, incluidos borradores,
y creación o verificación del tag ligero exacto en el job existente con escritura
de contenidos;
construcción, análisis y promoción protegida de Stable en un job con escritura
de paquetes; y un job separado
de finalización con escritura de contenidos que relee de forma independiente
los seis alias antes de crear y verificar el borrador exacto de GitHub Release.
El job de finalización adjunta automáticamente `stable-publication-reports.zip` y
`stable-promotion-journal.zip` de la misma ejecución tras verificar sus hashes.
Incluye los enlaces de acceso a fuentes y no sobrescribe un archivo existente
con contenido distinto. Un borrador correcto no necesita subidas manuales.
Como en Pollen Levels, revisa el borrador en GitHub Releases y pulsa Publish release
manualmente. Los alias Stable de GHCR ya se han promocionado en el workflow
autorizado; publicar el borrador no vuelve a moverlos. No se prevén tokens adicionales
de larga duración ni una GitHub App propia. Justo después de la guarda de
promoción registral se revalidan el origen y tag exactos y las evidencias
vigentes de CI/Edge antes de escribir el primer alias. No es un bloqueo
atómico de main y GHCR: el propietario debe pausar fusiones y otros
escritores de Stable durante la publicación autorizada y su finalización.
Una ejecución Edge posterior puede comenzar tras esta última comprobación;
no puede cambiar la evidencia aceptada de una promoción Stable completada.

### Control administrativo de transición

Antes de habilitar escrituras o crear el tag de release protegido,
el propietario debe registrar en #380 un inventario revisado de identidades
y rutas históricas de workflows, disparadores, reejecuciones, jobs activos y
escritores de ambos paquetes GHCR. El workflow histórico
`.github/workflows/publish-amd64.yml` (ID 318438492) debe estar deshabilitado
explícitamente y todas las rutas obsoletas de escritura y ejecuciones activas
controladas. Se conserva el archivo antiguo en su ruta original como workflow
inerte, sin disparador por tag, acceso al registro ni permisos de escritura.
Mantener deshabilitado su ID; no habilitarlo ni relanzarlo. Verificar el ID,
estado deshabilitado y ausencia de ejecuciones pendientes en main tras la
migración. El nuevo publicador comprueba ese estado en la validación inicial
e inmediatamente antes de promocionar; el ruleset no acredita los permisos
de escritores GHCR.

Mantener activo el ruleset `v*` con restricciones de modificación y borrado (y
non-fast-forward existente). Permitir la creación de tags nuevos, como en los otros
publicadores, para que el `GITHUB_TOKEN` existente cree el tag exacto. No se requieren
nuevos actores de bypass, permisos ni tokens de larga duración. El workflow rechaza
la restricción de creación antes de publicar. Si no se acredita la retirada histórica, no crear el tag.
No eliminar ni renombrar el workflow inerte ni relajar su estado deshabilitado.
Que el conector no pueda consultar un
endpoint administrativo no constituye una comprobación favorable. No probar
el control creando tags reales de release ni moviendo alias.

El publicador verifica la identidad y los avisos de los dos manifiestos AMD64.
El arranque, la autenticación y el aislamiento se prueban sobre el manifiesto
Runtime. Ambos manifiestos tienen informes SPDX y Trivy. Los registros del ZIP,
binario y licencia de Chromium acreditan procedencia. Trivy no analiza el
Chromium de ese ZIP. Los dos SPDX finales pasan `pyspdxtools` con las ruedas
fijadas en `scripts/spdx-validator-requirements.lock.txt`. La instalación usa
`pip --require-hashes` y solo ruedas. Si cambia la ABI del runner, revisar y
validar los nuevos hashes antes de publicar. Las vulnerabilidades CRITICAL
corregibles bloquean la promoción.

Cada alias debe resolver al **índice OCI** validado de su repositorio, que
contiene el manifiesto AMD64 probado:

| Repositorio | Alias |
| --- | --- |
| `ghcr.io/experience83/remote-dev-base` | `vMAJOR.MINOR.PATCH`, `stable-amd64` |
| `ghcr.io/experience83/remote-dev` | `vMAJOR.MINOR.PATCH`, `stable`, `stable-amd64`, `latest` |

Usar `ghcr.io/experience83/remote-dev:stable-amd64` como selector estable AMD64.

Antes de escribir, la guarda lee los seis alias e impide sobrescribir tags de
versión o retroceder. El publicador rechaza las reejecuciones del workflow.
La promoción en GHCR no es atómica. Un fallo puede dejar actualizado un
subconjunto de los seis alias.

### Si falla la finalización de GitHub Release

No relanzar el publicador ni reconstruir imágenes. Mantener main y otros
escritores pausados; revisar el job de publicación original correcto, su
origen/tag, digest Edge aceptado, diario de promoción y los seis alias vivos.
Si coinciden con el candidato exacto escaneado, comprobar primero si existe
una GitHub Release para el tag protegido. Si falta, el propietario puede
autorizar por separado la creación manual del borrador; si existe, verificar su origen
y digests registrados. Un borrador debe seguir como tal hasta que lo publique el
propietario; no sobrescribir una release publicada. Autorizar solo las correcciones
necesarias. Si falta evidencia o difiere un alias, reconciliar manualmente;
no crear ni editar primero la Release.

### Reconciliar una promoción parcial

1. Detener todos los escritores del registro y las reejecuciones históricas.
   Conservar los logs, `stable-promotion-preflight.json`, los metadatos de
   promoción y los digests de los índices candidatos y aceptados. Inventariar
   los seis alias de la tabla, con digest o ausencia anterior y actual.
   Contrastar también los dos alias de contenido con los digests candidatos.
   Ambos índices deben poder recuperarse por digest antes del primer tag
   de versión. Estos alias apuntan a los mismos índices y no son canales.
2. Identificar las escrituras completadas. Si existía una release anterior,
   el operador puede restaurar sus alias con los índices previos registrados.
   Conciliar también ambos tags de versión. Si se publicó Base y falló Runtime,
   restaurar únicamente `stable-amd64` de Base deja un tag de versión huérfano
   y bloquea el reintento. Para autorizar la finalización se deben usar los
   índices exactos del candidato revisado y escaneado.
3. En la primera publicación, los alias antes ausentes carecen de digest
   previo. Recuperar la ausencia exige autorización del operador y verificar
   cada tag y dependencia afectados. Borrar una versión GHCR puede eliminar
   todos los alias ligados al digest. Si no hay retirada segura, documentar
   el bloqueo y conservar la versión compartida.
4. Tras la reconciliación autorizada, releer los seis alias, incluidas las
   ausencias esperadas. Verificar las condiciones de la guarda antes de
   decidir otro intento.

Consultar la [guía de borrado y restauración de versiones de GitHub](https://docs.github.com/en/packages/learn-github-packages/deleting-and-restoring-a-package).
Antes de publicar, verificar las reglas efectivas de `v*` y el control administrativo de transición anterior. Los workflows de tags anteriores a la guarda carecen de ese control.

## Elección de canal por el operador

Usa un canal de madurez en la configuración normal y cámbialo solo de forma intencionada:

```dotenv
# Candidato revisado todavía no fusionado
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:dev-amd64

# Build experimental integrado actual
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:edge-amd64

# Estable, cuando exista una release estable
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:stable-amd64
```

Para validación exacta o rollback, fija el digest inmutable:

```dotenv
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev@sha256:<digest>
```

No dependas de un tag mutable ni de la fecha legible de edge cuando importe la reproducción exacta.

## Checklist de release estable

Antes del lanzamiento que crea el tag Git estable, comprueba la evidencia CI/Edge del `main` exacto revisado y la aceptación del despliegue aplicable. Si solo cambia el publicador, puede conservarse la evidencia del runtime previamente probado, sin afirmar que se desplegó el digest nuevo. Verifica que:

1. La validación del repositorio y toda la suite AMD64 de build/smoke pasan.
2. Existe la raíz TrueNAS prevista creada por el administrador y bootstrap/preflight de la misma revisión pasan.
3. El layout Host Path de referencia TrueNAS cumple el contrato Generic/POSIX de estado privado o existe una decisión equivalente explícitamente documentada; ejecuta el audit ACL del host cuando corresponda.
4. Launcher y agentes habilitados utilizan la referencia/digest común previsto manteniendo montajes escribibles/privados disjuntos.
5. Se verifica origen/CSP/navegación del launcher sin contraseña; no recibe estado/contraseña de agentes ni socket del motor de contenedores y está vinculado únicamente a la red privada/de confianza prevista. Una futura entrada segura central no forma parte de la afirmación estable actual salvo que #181 cambie explícitamente ese límite antes.
6. Los endpoints Codex y Antigravity habilitado se autentican mediante sus entradas de configuración separadas; el soporte actual no exige que esos valores de contraseña sean distintos ni que cumplan una longitud mínima/composición impuesta por el proyecto.
7. Workspace/proyectos, estado del agente, GitHub/Git/SSH y estado runtime que deba persistir sobreviven stop/start y recreación.
8. Login de dispositivo Codex, Resume de sesiones y las rutas soportadas autonomous/guarded funcionan en el despliegue objetivo.
9. Si Antigravity forma parte del soporte anunciado, su ruta explícita de runtime del proveedor, estado actual de admisión/integridad y restricciones experimentales siguen siendo válidos; #53 no tiene un bloqueo out-of-cycle pendiente para esa afirmación exacta.
10. Las integraciones externas opcionales incluidas en el soporte anunciado mantienen sus límites documentados de privacidad/credenciales.
11. `CHANGELOG.md` tiene una sección estable fechada derivada del contenido revisado de `Unreleased`.
12. La evidencia del repositorio/release no contiene credenciales, rutas de infraestructura privada ni datos sensibles de cuenta/sesión.
13. El tracker de release activo (#462 en este corte) no contiene ningún issue pendiente que contradiga la afirmación estable que realmente se va a realizar.

**Después de crear el tag Git revisado: controles del candidato stable, promoción y aceptación posterior** (en ese orden):

1. Construir localmente los candidatos de base y runtime stable; vincular los digests del índice OCI y los manifiestos AMD64 exactos al SHA, versión y canal del código etiquetado; ejecutar smoke de arranque, autenticación y aislamiento sobre ese candidato.
2. Validar avisos y ambos SPDX, incluida la evidencia suplementaria del paquete/archivos Chromium, y los dos informes Trivy vinculados al candidato con cobertura de paquetes Ubuntu y lenguajes. Rechazar hallazgos `CRITICAL` corregibles.
3. Tras comprobar los índices locales, sus atestaciones y la disponibilidad de fuentes, ejecutar la guarda de inmutabilidad de tags SemVer y avance monótono de stable. Tras superar todos los controles, enviar cada índice completo con su alias de contenido `index-sha256-<hex>`, ya que Docker exige un tag. Este prefijo evita el reservado para referencias OCI. Verificar ambos por digest y releer sus alias antes de crear los tags de versión desde los índices verificados. Después promocionar y releer los demás alias. Comprobar que el índice OCI promocionado contiene el manifiesto AMD64 exacto ya probado. Las escrituras registrales no son atómicas: un job fallido puede haber movido algunos alias y exigir reconciliación humana por digest inmutable.
4. Releer de forma independiente los seis alias, crear y verificar el borrador exacto de GitHub Release y, después, revisarlo y publicarlo manualmente en GitHub Releases; verificar la release publicada y su condición latest. Si existe el tag sin release completada o la promoción fue parcial, reconciliar los digests registrados antes de otro intento; no reconstruir, sobrescribir ni relanzar el publicador histórico a ciegas.
5. Comprobar la imagen estable resultante en TrueNAS conforme a la aceptación del operador antes de dar la release por completada.

El trabajo opcional/futuro #181/#170/#124/#95/#159/#71/#112/#121/#148/#151 no se convierte automáticamente en bloqueo estable salvo que el tracker de release activo o su issue correspondiente identifique una dependencia concreta para la release.

## Rollback

Registra el digest OCI probado y el SHA completo antes de cambiar de canal de madurez o desplegar una imagen nueva.

Para volver a una imagen anterior sin alterar la semántica del layout persistente:

```dotenv
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev@sha256:<known-good-digest>
```

Después recrea todos los servicios del stack con esa referencia exacta.

El rollback no debe ampliar montajes ni copiar/migrar estado silenciosamente. Si una release nueva cambia un contrato en disco, sigue el procedimiento de migración/rollback expresamente documentado para ese contrato en vez de asumir que una imagen anterior puede reinterpretar de forma segura los datos persistentes más nuevos.

### Recuperación automática de fuentes Edge (#453)

El workflow de recuperación solo solicita el archivo de fuentes ante un fallo previo a la exportación del despacho manual original del propietario. Comprueba el incidente exacto con la acción fijada por SHA, solicita el archivador de `third-party-sources/main` con parámetros vacíos, espera hasta 48 minutos al ID devuelto y vuelve a comprobar el catálogo. El cron solo consulta. Una vez disponibles las fuentes, inicia un nuevo despacho manual de Edge desde main. GitHub conserva los privilegios del actor original al reejecutar, por lo que se rechazan todos los reintentos del publicador.

Si falló un envío, conserva los registros y los digests. Comprueba los dos índices por digest y sus alias de contenido `index-sha256-<hex>`. Si falta alguno, comprueba que los tags de revisión y canal siguen intactos. Conserva cualquier índice ya enviado, no muevas tags y, tras verificar las fuentes, inicia un nuevo despacho manual del propietario desde main. Si un alias apunta a otro digest o cambió algún tag, detente y concilia el incidente antes de continuar.

Si ambos índices y sus alias están disponibles, contrasta los dos tags `sha-<commit>`, Base `edge-amd64` y Runtime `edge` y `edge-amd64` con los digests registrados. Edge solo mueve los tags de revisión tras verificar ambos índices y sus alias de contenido. La etiqueta de revisión puede cambiar en otra construcción del mismo commit. Usa el digest y el recibo para identificar la entrega.

La App privada Source-Recovery debe instalarse únicamente en `eXPerience83/third-party-sources`, con Actions lectura/escritura y Metadata solo lectura. Configurar `SOURCE_RECOVERY_CLIENT_ID` y `SOURCE_RECOVERY_PRIVATE_KEY` en Remote Dev y `SOURCE_RECOVERY_APP_ACTOR_ID` con el ID exacto del bot en Sources. El token temporal se limita explícitamente al repositorio de archivo y Actions escritura, y la acción oficial fijada por SHA lo revoca. No exponer credenciales en PR o logs. La ejecución manual de **Recover Edge after source archiving** sobre main, solo por el propietario, comprueba los repositorios del token explícitamente limitado y después lanza una prueba autenticada con `dry_run: true`, verificando que el job de archivo se omite. Nunca solicita reintento de Edge. Esto acredita la clave, la capacidad efectiva del token y su ámbito de repositorios, no el alcance de toda la instalación ni todos los permisos concedidos. Comprobar la instalación y los permisos completos en la configuración de GitHub. No se genera ningún token para toda la instalación. La recuperación y el reintento acotado se han observado posteriormente ante faltantes reales. Consulta la [evidencia del 24 de diciembre de 2026](publication-evidence/2026-12-24.md) para conocer las identidades exactas y sus límites.

## Mantenimiento GHCR: primera retirada acotada (#269)

El workflow manual **GHCR cleanup** sobre `main` conserva la simulación como modo predeterminado (`retirement_mode=preview`); su job de inventario tiene permisos de lectura. Con `runtime_reference_review=true`, revisa manifiestos, referencias entrantes, aliases y pines. Solo propone los IDs 1225196851, 1283530770 y 1524228192 de Runtime, con sus digests y tags históricos exactos; conserva ambos hijos del índice #312 y todas las restantes versiones, Base incluida. #324 ya retirado no se vuelve a seleccionar. El resultado previo #489, run 50023481203, inspeccionó 692/692 manifiestos Runtime sin errores ni referencias entrantes a esas raíces. La doble respuesta 404 de referrers API y etiqueta alternativa es evidencia OCI, no prueba de ausencia de consumidores externos.

Antes de aplicar, comprobar que el PR del mecanismo esté integrado tras CI y Full Review, que las publicaciones hayan terminado, y revisar explícitamente despliegues externos, rollback, evidencias y obligaciones de conservación. No iniciar nuevos publicadores durante la operación. Una simulación válida imprime `approval_sha256`, ligado al SHA de main, lote y ambos inventarios. Solo el propietario puede iniciar una **nueva** ejecución con `retirement_mode=apply`, `runtime_reference_review=true`, `approved_plan` igual a esa huella y `external_refs_reviewed=true`. No usar Re-run para aplicar. El job de escritura separado revalida el plan y usa únicamente la API nativa de Packages para los tres IDs exactos; no hay PAT, política por edad ni borrado de blobs/hijos. Comprueba los inventarios y la accesibilidad de pines/aliases antes y después de cada DELETE. Ante cambios de main, otro workflow activo, errores, falta de acceso o un resultado ambiguo, se detiene sin reintentar. Estas comprobaciones no constituyen un bloqueo global del registro. Si el lote queda parcialmente ejecutado, reconciliar el recibo y revisar de nuevo antes de cualquier intervención; no relanzar a ciegas. Si las tres raíces ya no están activas, la simulación no emite una nueva aprobación. Una simulación exitosa no autoriza ni acredita borrado. El token requiere permiso administrativo efectivo en el paquete y la API puede rechazar versiones públicas por sus límites. Registrar el resultado real y conservar las evidencias de publicación y fuentes por separado.

La aplicación exige además `preview_run`, ID de una ejecución exitosa del mismo workflow, propietario y revisión de main, con la huella exacta en sus logs. Conservar el recibo `GHCR_BASELINE` antes de aplicar: contiene el inventario público Runtime y únicamente la huella del inventario privado Base. Guardar los logs antes de su caducidad; la huella de Base permite detectar cambios, no reconstruir su inventario.

La modalidad `diagnostic` permite una revisión completa de referencias sin emitir aprobación, incluso si el lote está parcialmente retirado. GitHub CLI puede etiquetar líneas como `UNKNOWN STEP`: el verificador exige además el éxito del paso completo mediante la API de Jobs.
