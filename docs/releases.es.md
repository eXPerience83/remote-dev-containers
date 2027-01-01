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
edge -> stable = latest
```

Estos conceptos permanecen separados de la identidad legible del build y de la procedencia inmutable. La primera estable v0.2.0 se publicó el 5/11/2026, seguida de v0.3.0 el 22/11/2026 (alcance y aceptación en #346). La estable v0.3.1 se publicó el 24/11/2026 como actualización de mantenimiento y seguridad seguida en #377. Preparar el código **no** publica una imagen ni mueve `stable`/`latest`. Edge conserva su identidad fechada.

Para nuevas estables, utiliza el workflow Release Stable AMD64 descrito más abajo, lanzado por el propietario con la versión exacta revisada que coincida con `versions.env`. El publicador #380 permite publicar con autorización expresa del propietario tras los controles de solo lectura y aceptación; dry run es opcional y está desmarcado por defecto. El workflow histórico está retirado en su ruta original y se ha revisado el inventario administrativo en [#380](https://github.com/eXPerience83/remote-dev-containers/issues/380); conserva y vuelve a comprobar esos controles antes de publicar. Antes de crear un tag de release, verifica las reglas efectivas de inmutabilidad de tags `v*` y todos los escritores GHCR autorizados; no relances publicadores obsoletos. Hasta la publicación autorizada, conserva los últimos índices OCI estables. La promoción no es atómica: un fallo parcial exige inventariar y reconciliar los cuatro alias. Utiliza `edge`/`edge-amd64` solo para pruebas experimentales.

## Capas de identidad

De la identidad más fuerte para reproducir a la etiqueta más orientada a personas:

1. **Digest OCI** — `@sha256:<digest>` identifica exactamente el objeto inmutable del registro y es la referencia más fuerte para rollback/reproducción.
2. **Revisión completa del código fuente** — el SHA completo del commit Git identifica el árbol de código. Las revisiones publicadas de Edge reciben tags `sha-<full-sha>`; Beta usa su propio tag versionado y digest.
3. **Identidad de build/release** — edge usa `edge-YYYY.MM.DD-<7-char-sha>`; beta usa `vMAJOR.MINOR.PATCH-beta.N`; stable usa `vMAJOR.MINOR.PATCH` exacto; los candidatos históricos de PR conservan su identidad original.
4. **Canal** — `edge`, `beta` o `stable` es el puntero mutable de madurez. `latest` es siempre un alias de `stable`.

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
| `edge` / `edge-amd64` | `main` integrado | Mutable después de una publicación edge correcta | Despliegue experimental normal |
| `beta` / `beta-amd64` | Beta publicada expresamente | Mutable tras publicar una Beta posterior | Pruebas de prerelease |
| `stable` / `stable-amd64` | Última release SemVer estable explícita | Mutable solo al publicar una estable posterior | Despliegue estable cuando exista |
| `latest` | Exactamente el mismo digest que `stable` | Se mueve solo con `stable` | Alias convencional de estable |
| `vMAJOR.MINOR.PATCH` | Tag exacto de release estable | Direccionado por versión | Release estable con nombre |
| `vMAJOR.MINOR.PATCH-beta.N` | Publicación Beta exacta | Direccionado por versión | Prerelease con nombre |
| `sha-<full-sha>` | Una revisión Edge publicada | Direccionado por fuente | Auditoría de una revisión Edge integrada |
| `@sha256:<digest>` | Manifest OCI exacto | Inmutable | Validación/reproducción/rollback exactos |

`latest` es siempre un alias de `stable`; nunca debe apuntar a `dev` ni a `edge`.

Mientras no exista publicación runtime multi-arquitectura, los tags genéricos de canal y sus variantes `*-amd64` resuelven al build AMD64. Se mantienen recomendados `edge-amd64` y el futuro `stable-amd64` para que una ampliación de arquitecturas sea explícita.

## Validación antes de integrar

Utiliza CI o builds locales de la revisión exacta. Las referencias `dev` / `dev-amd64` y `candidate-pr-<PR>-<short-sha>` son históricas. Conserva los digests y las evidencias de entrega. Los comentarios de PR ya no publican imágenes.

Los selectores históricos como `dev-amd64` pueden dejar de resolver al retirar candidatos obsoletos. Antes de volver a descargar o desplegar, verifica la revisión prevista y cambia a `REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:edge-amd64` para builds experimentales integrados o fija una imagen conservada con `ghcr.io/experience83/remote-dev@sha256:<digest>`.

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

## Beta AMD64 (#538)

Con el Environment de revisión operativa configurado, el propietario
autorizado puede lanzar **Publish Beta AMD64** desde el `main` revisado
con un `beta_number` positivo. La identidad deriva de `BASE_VERSION` del
commit, por ejemplo `v0.5.0-beta.1`. El ensayo sin publicación está activado
por defecto. Construye y valida la imagen localmente y sube las evidencias.
No solicita una excepción real ni hace envíos a GHCR. Una publicación
autorizada por separado usa la construcción de Edge y la misma admisión
nativa CRITICAL, con un único paquete Runtime. Crea el tag versionado en GHCR
y mueve solo `beta` y `beta-amd64`. `latest` sigue siendo Stable.

Para las pruebas posteriores, usa el recibo Beta, el SHA revisado y el digest
inmutable. La retención vigente protege los tags versionados y los alias de
Beta. Antes de construir para publicación, el publicador consulta GHCR público
y rechaza reutilizar un tag versionado, publicar una Beta igual o inferior a
otra existente, publicar una Beta cuya versión base no supere todas las Stable
publicadas, o continuar si los dos alias existentes discrepan. El ensayo omite esta consulta. Edge y Beta
se ejecutan en serie sin cancelar el job que ya se está ejecutando. Concilia
por digest cualquier promoción parcial solo con autorización separada del
propietario, conservando el digest revisado, antes de un nuevo despacho. Beta aplica el
control completo de fuentes. Si faltan fuentes en Beta, recoge cada par exacto
de paquete fuente Ubuntu y versión del control fallido en el log del build.
Tras autorizar por separado la publicación de esas fuentes, el propietario
puede lanzar [Archive missing Ubuntu sources](https://github.com/eXPerience83/third-party-sources/actions/workflows/archive-ubuntu.yml)
desde `main` de Sources, con `distribution=ubuntu` y los valores exactos de
`package` y `version` para un par por despacho. Deja `publication_run` vacío.
Confirma la disponibilidad pública de todos los pares en el catálogo antes de
lanzar un candidato Beta nuevo. La recuperación automática por incidente también cubre Beta cuando la guarda
exclusiva de publicación pasó antes de fallar la comprobación de fuentes en
el build. El dry run omite esa guarda.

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
y digest de Runtime (esquema 2). Stable verifica el comprobante y el tag
`sha-<full-sha>` de Runtime. Si el recibo histórico incluye dos digests, exige
además la coincidencia del tag de Base. Si no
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
los cuatro alias antes de crear y verificar el borrador exacto de GitHub Release.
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

El publicador construye Runtime una sola vez con Base como etapa interna.
Verifica la identidad, los avisos, el arranque, la autenticación y el aislamiento
sobre el manifiesto AMD64. Contrasta el digest de Ubuntu fijado en `versions.env`
con la procedencia de BuildKit. El SPDX y Trivy cubren la imagen final.
Los registros del ZIP, binario y licencia de Chromium acreditan procedencia.
Trivy no analiza el Chromium de ese ZIP. El SPDX pasa `pyspdxtools` con las ruedas
fijadas en `scripts/spdx-validator-requirements.lock.txt`. La instalación usa
`pip --require-hashes` y solo ruedas. Si cambia la ABI del runner, revisar y
validar los nuevos hashes antes de publicar. Los hallazgos CRITICAL bloquean la promoción salvo autorización expresa
vigente para los informes y digests exactos.

Si los hallazgos CRITICAL requieren una excepción, el publicador inicia
**CRITICAL review decision** automáticamente. Revisa el candidato exacto y
sus evidencias en el workflow auxiliar. Después, en **Review deployments**,
elige `critical-review-publication` y aprueba con el comentario vacío, o
rechaza. El plazo
de decisión es de 15 minutos. Una aprobación válida da al original cinco
minutos para promocionar, con una comprobación antes de cada escritura en el
registro. Si se interrumpe, concilia las escrituras ya realizadas.

Antes de habilitar esta política, configura `critical-review-publication`
con solo `eXPerience83` como revisor, **Prevent self-review** activo,
bypass administrativo desactivado, únicamente la rama `main` y sin
secretos. La imagen se mantiene en el runner original. El publicador usa
`actions: write` para despachar y cancelar y `deployments: read` para
comprobar la protección. No necesita otro token ni servicio. Consulta la
[guía de revisión operativa de CRITICAL](critical-review-pilot.es.md).

Solo se publica el **índice OCI** probado de Runtime. Base es una etapa interna. Los alias
previos de Base pertenecen al historial y quedan fuera de esta promoción.

| Repositorio | Alias |
| --- | --- |
| `ghcr.io/experience83/remote-dev` | `vMAJOR.MINOR.PATCH`, `stable`, `stable-amd64`, `latest` |

Usar `ghcr.io/experience83/remote-dev:stable-amd64` como selector estable AMD64.

Antes de escribir, la guarda lee los cuatro alias e impide sobrescribir tags de
versión o retroceder. El publicador rechaza las reejecuciones del workflow.
La promoción en GHCR no es atómica. Un fallo puede dejar actualizado un
subconjunto de los cuatro alias.

### Si falla la finalización de GitHub Release

No relanzar el publicador ni reconstruir imágenes. Mantener main y otros
escritores pausados; revisar el job de publicación original correcto, su
origen/tag, digest Edge aceptado, diario de promoción y los cuatro alias vivos.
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
   los cuatro alias de la tabla, con digest o ausencia anterior y actual.
   Verificar por digest el índice de Runtime y su alias de contenido.
2. Identificar las escrituras completadas, incluido el tag de versión. Restaurar
   los alias de una release anterior con su digest registrado o completar la
   promoción autorizada con el único índice revisado y escaneado. En incidentes
   históricos de dos paquetes, conciliar también el tag y alias de Base.
3. En la primera publicación, los alias antes ausentes carecen de digest
   previo. Recuperar la ausencia exige autorización del operador y verificar
   cada tag y dependencia afectados. Borrar una versión GHCR puede eliminar
   todos los alias ligados al digest. Si no hay retirada segura, documentar
   el bloqueo y conservar la versión compartida.
4. Tras la reconciliación autorizada, releer los cuatro alias, incluidas las
   ausencias esperadas. Verificar las condiciones de la guarda antes de
   decidir otro intento.

Consultar la [guía de borrado y restauración de versiones de GitHub](https://docs.github.com/en/packages/learn-github-packages/deleting-and-restoring-a-package).
Antes de publicar, verificar las reglas efectivas de `v*` y el control administrativo de transición anterior. Los workflows de tags anteriores a la guarda carecen de ese control.

## Elección de canal por el operador

Usa un canal de madurez en la configuración normal y cámbialo solo de forma intencionada:

```dotenv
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

1. Construir Runtime localmente con Base interna. Vincular índice y manifiesto AMD64 al SHA, versión y canal. Verificar arranque, autenticación y aislamiento.
2. Validar avisos, SPDX, evidencia de Chromium y Trivy con cobertura Ubuntu y de lenguajes. Bloquear hallazgos `CRITICAL` salvo autorización vigente para ese candidato.
3. Verificar el índice local, atestaciones y fuentes. Comprobar las versiones Stable inmutables del inventario completo de GHCR y los alias. Una versión superior de una promoción parcial bloquea un candidato anterior aunque los alias sigan atrasados o falten. Repetir la comprobación justo antes de escribir el tag inmutable. Enviar Runtime bajo `index-sha256-<hex>`, comprobar digest y manifiesto AMD64 y releer el alias de contenido antes del tag de versión. Promocionar y verificar los demás alias. Si hay escrituras parciales, conciliar por digest.
4. Releer de forma independiente los cuatro alias, crear y verificar el borrador exacto de GitHub Release y, después, revisarlo y publicarlo manualmente en GitHub Releases; verificar la release publicada y su condición latest. Si existe el tag sin release completada o la promoción fue parcial, reconciliar los digests registrados antes de otro intento; no reconstruir, sobrescribir ni relanzar el publicador histórico a ciegas.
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

### Recuperación de fuentes de Edge, Beta y Stable (#453)

El fallo de la comprobación de fuentes antes de exportar una imagen activa la inspección del despacho manual original del propietario. La acción fijada por SHA comprueba el ID de Edge, Beta o Stable y el catálogo. Si faltan fuentes, envía únicamente ese ID como `publication_run` a `third-party-sources/main`. Sources revisa el mismo incidente y los pares pendientes antes de escribir. Remote Dev valida el ID devuelto y registra el enlace. Si la recuperación sigue pendiente, el runner termina. Sources verifica los archivos públicos antes de añadirlos al catálogo. Comprueba el resultado enlazado y los pares exactos en el catálogo público antes de continuar. La siguiente publicación vuelve a validar la cobertura. El propietario debe decidir el siguiente despacho después de comprobar el estado de la publicación. Los reintentos del publicador se rechazan.

Si falló un envío, conserva los registros y comprueba el índice Runtime por digest y su alias `index-sha256-<hex>`. Contrasta `sha-<commit>`, `edge` y `edge-amd64` con los valores registrados. Si algún tag cambió, concilia primero. Si el envío quedó incompleto y los tags siguen intactos, conserva el índice ya enviado y vuelve a comprobar las fuentes antes de un nuevo despacho manual. En incidentes históricos con dos digests, contrasta también el índice, el alias de contenido y los tags de Base. El digest y el recibo identifican la entrega.

La App privada Source-Recovery debe instalarse únicamente en `eXPerience83/third-party-sources`, con Actions lectura/escritura y Metadata solo lectura. Configurar `SOURCE_RECOVERY_CLIENT_ID` y `SOURCE_RECOVERY_PRIVATE_KEY` en Remote Dev y `SOURCE_RECOVERY_APP_ACTOR_ID` con el ID exacto del bot en Sources. El token temporal se limita explícitamente al repositorio de archivo y Actions escritura, y la acción oficial fijada por SHA lo revoca. No exponer credenciales en PR o logs. La ejecución manual de **Recover missing sources after a manual publication attempt** sobre main, solo por el propietario, comprueba los repositorios del token explícitamente limitado y después lanza una prueba autenticada con `dry_run: true`, verificando que el job de archivo se omite. Nunca solicita reintento de Edge. Esto acredita la clave, la capacidad efectiva del token y su ámbito de repositorios, no el alcance de toda la instalación ni todos los permisos concedidos. Comprobar la instalación y los permisos completos en la configuración de GitHub. No se genera ningún token para toda la instalación. La [evidencia del 24 de diciembre de 2026](publication-evidence/2026-12-24.md) corresponde al flujo histórico con un segundo intento. El flujo actual vincula la recuperación a `publication_run` y exige un nuevo despacho manual.

## Mantenimiento GHCR: primera retirada acotada (#269)

El workflow manual **GHCR cleanup** sobre `main` conserva la simulación como modo predeterminado (`retirement_mode=preview`); su job de inventario tiene permisos de lectura. Con `runtime_reference_review=true`, revisa manifiestos, referencias entrantes, aliases y pines. Solo propone los IDs 1225196851, 1283530770 y 1524228192 de Runtime, con sus digests y tags históricos exactos; conserva ambos hijos del índice #312 y todas las restantes versiones, Base incluida. #324 ya retirado no se vuelve a seleccionar. El resultado previo #489, run 50023481203, inspeccionó 692/692 manifiestos Runtime sin errores ni referencias entrantes a esas raíces. La doble respuesta 404 de referrers API y etiqueta alternativa es evidencia OCI, no prueba de ausencia de consumidores externos.

Antes de aplicar, comprobar que el PR del mecanismo esté integrado tras CI y Full Review, que las publicaciones hayan terminado, y revisar explícitamente despliegues externos, rollback, evidencias y obligaciones de conservación. No iniciar nuevos publicadores durante la operación. Una simulación válida imprime `approval_sha256`, ligado al SHA de main, lote y ambos inventarios. Solo el propietario puede iniciar una **nueva** ejecución con `retirement_mode=apply`, `runtime_reference_review=true`, `approved_plan` igual a esa huella y `external_refs_reviewed=true`. No usar Re-run para aplicar. El job de escritura separado revalida el plan y usa únicamente la API nativa de Packages para los tres IDs exactos; no hay PAT, política por edad ni borrado de blobs/hijos. Comprueba los inventarios y la accesibilidad de pines/aliases antes y después de cada DELETE. Ante cambios de main, otro workflow activo, errores, falta de acceso o un resultado ambiguo, se detiene sin reintentar. Estas comprobaciones no constituyen un bloqueo global del registro. Si el lote queda parcialmente ejecutado, reconciliar el recibo y revisar de nuevo antes de cualquier intervención; no relanzar a ciegas. Si las tres raíces ya no están activas, la simulación no emite una nueva aprobación. Una simulación exitosa no autoriza ni acredita borrado. El token requiere permiso administrativo efectivo en el paquete y la API puede rechazar versiones públicas por sus límites. Registrar el resultado real y conservar las evidencias de publicación y fuentes por separado.

La aplicación exige además `preview_run`, ID de una ejecución exitosa del mismo workflow, propietario y revisión de main, con la huella exacta en sus logs. Conservar el recibo `GHCR_BASELINE` antes de aplicar: contiene el inventario público Runtime y únicamente la huella del inventario privado Base. Guardar los logs antes de su caducidad; la huella de Base permite detectar cambios, no reconstruir su inventario.

La modalidad `diagnostic` permite una revisión completa de referencias sin emitir aprobación, incluso si el lote está parcialmente retirado. GitHub CLI puede etiquetar líneas como `UNKNOWN STEP`: el verificador exige además el éxito del paso completo mediante la API de Jobs.
