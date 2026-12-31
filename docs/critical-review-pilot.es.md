# Piloto de revisión nativa de CRITICAL

[English](critical-review-pilot.md) · [Remote #535](https://github.com/eXPerience83/remote-dev-containers/issues/535)

El piloto ensaya en Actions una publicación Edge sintética. Usa datos simulados
y carece de acceso al registro. El workflow auxiliar compartido también gestiona
la [revisión nativa de publicación](releases.es.md) tras autorizar la integración
revisada de forma independiente. Ambos procedimientos usan Environments distintos.

## Diseño

El job original prepara el resumen y sube las evidencias. Si hay hallazgos
CRITICAL, despacha un único workflow auxiliar con el resumen Markdown
vinculado, limitado a 32 KiB. Un job auxiliar sin protección verifica el
hash, muestra el riesgo y enlaza las evidencias originales antes de que el
job protegido solicite la decisión. GitHub solo garantiza el resumen de un
job cuando termina, así que el runner original puede seguir esperando sin
ocultar el riesgo. El job protegido comprueba el plazo. GitHub documenta que
`environment.deployment: false` conserva los revisores obligatorios y evita
crear el registro de despliegue. El job original usa el ID devuelto por la API
de despacho con la versión `2026-03-10` fijada. No busca ejecuciones por nombre
o por orden de llegada.

La solicitud vincula repositorio, workflow, canal, SHA, ejecución original
y primer intento, digest, bytes exactos del informe y las evidencias, referencia,
motivo propuesto y plazo. El job original comprueba el repositorio, ruta del
workflow, SHA, rama, actor del despacho, primer intento, título y vigencia de la
ejecución auxiliar. Su éxito por sí solo no autoriza escrituras. El historial
debe contener una única aprobación con comentario vacío de la cuenta numérica
del propietario para el Environment configurado. La verificación rechaza un
bypass comunicado o un comentario de bypass y exige la misma protección antes
y después de la revisión. GitHub documenta que la vía de bypass utiliza una
descripción. Comprueba el comportamiento real del historial y desactiva el
bypass administrativo en Settings antes del ensayo. El flujo operativo exige que la API del Environment confirme explícitamente
que el bypass está desactivado y compara las protecciones antes y después
de la revisión. La aprobación acredita una decisión registrada
por la cuenta autorizada. El historial no distingue el dispositivo ni un clic
en el navegador de una llamada a la API hecha con esa cuenta.

El Environment debe devolver exactamente una regla de revisores obligatorios y
una de política de rama. La consulta específica de políticas debe identificar
explícitamente una única rama llamada `main`. Algunos ejemplos de GitHub
omiten el campo `type`. El piloto bloquea si falta ese campo. Compruébalo en
el ensayo real.

El resumen muestra hallazgos nuevos, iguales y retirados frente a la referencia
sintética, versiones instaladas, parches conocidos, hashes de las evidencias y
el motivo propuesto. El historial de GitHub no expone la hora de la decisión.
El recibo guarda cuándo verificó la aprobación el job original, lo que debe
ocurrir dentro de **15 minutos**. La verificación abre una ventana separada de
**5 minutos** para la promoción simulada. Antes de cada operación simulada se
revalidan el candidato y sus evidencias, el estado de main y de ambas
ejecuciones, las reglas, la aprobación y la caducidad. Los 15 minutos incluyen
la cola y el sondeo. Aprueba con margen para la comprobación final. Un nuevo
intento o ejecución necesita otra decisión.

Las guardas sintéticas representan el orden y resultado de controles
independientes. El validador real de Trivy comprueba el esquema, cobertura e
identidad exacta de imagen del informe. Los publicadores conservan
los controles reales de smoke, licencias y avisos, correspondencia de fuentes,
SPDX/SBOM, integridad y procedencia BuildKit. Una decisión sobre CRITICAL no
puede dispensarlos. Mantén la relectura del registro y las verificaciones
inmediatamente anteriores al envío del contenido y a cada escritura de alias.
Stable conserva además las guardas de versión e inmutabilidad y la autorización
separada de la etiqueta y del borrador de release. Una decisión Edge no
autoriza Stable ni otro digest. En producción, el resumen debe comparar solo
referencias con trazabilidad y cobertura de análisis verificadas e indicar
cuando no exista una comparación válida. El motivo propuesto debe explicar
el riesgo residual concreto y la disponibilidad de parches.

| Diseño | Consecuencia |
| --- | --- |
| Revisión nativa auxiliar | Navegador móvil sin copiar ID, calcular caducidad ni escribir texto. La imagen se queda en el runner original. El despacho y la cancelación requieren escritura de Actions en todo el repositorio para el job solicitante. |
| Environment en el publicador | GitHub lo aplica antes de iniciar un job. Usarlo después del análisis exigiría otro job y transferir el OCI, subir provisionalmente la imagen o reconstruirla. |
| Despacho manual del propietario con ID y motivo predefinido | Permitiría comprobar con lectura de Actions el propietario y la solicitud exacta. El propietario tendría que localizar el workflow y trasladar el ID. Rechazo, avisos y compatibilidad en privados requieren un diseño propio. |

El token del job sintético tiene `contents: read`, `deployments: read` y
`actions: write`. El workflow auxiliar no solicita permisos de repositorio ni
hace checkout. El solicitante sintético y el auxiliar carecen de escritura de paquetes o
contenidos, secretos del Environment y comandos de publicación. GitHub no limita
`actions: write` a un fichero de workflow. El token puede despachar o cancelar
ejecuciones elegibles y realizar otras mutaciones de Actions en el repositorio.
Usa el piloto en `main` de confianza, deja el Environment sin secretos y revisa
este permiso por separado antes de activar la revisión operativa. Con un informe
sintético limpio el script no hace consultas de revisión.

La revisión ocupa hasta 15 minutos adicionales del runner original y dos jobs
auxiliares breves. GitHub mantiene el job protegido en cola sin runner mientras
espera. Con un sondeo cada 30 segundos y cuatro escrituras simuladas, una
aprobación normal tardía supone alrededor de 60 llamadas de Actions y
metadatos. Los fallos y límites de la API bloquean. Remote es público y no
requiere servicios, tokens, dependencias, transferencias OCI ni funciones de
pago adicionales. Seis Edge correctas recientes duraron alrededor de 9–13
minutos de principio a fin. Ambos jobs de publicación tienen un máximo de
120 minutos. Reserva 20 minutos más el margen operativo para pedir 15 minutos
de revisión y disponer de 5 para promocionar. Una revisión de 30 minutos
requeriría 35 minutos más margen, hasta 30 consultas y 15 minutos de runner
adicionales. Valórala después de medir el piloto de 15 minutos.

## Revisión operativa

1. Tras autorizar la activación, configura `critical-review-publication` con
   las mismas reglas de revisor y rama que el Environment sintético descrito
   abajo. Mantén separados ambos Environments.
2. Lanza la publicación prevista desde `main` revisado. Un informe completo sin
   hallazgos CRITICAL continúa automáticamente. Si el original pide revisión,
   abre su auxiliar exacto y verifica canal, SHA, digest, hallazgos, alcance y
   evidencias.
3. En **Review deployments**, selecciona `critical-review-publication`.
   Aprueba con el comentario vacío o elige **Reject**. El original verifica
   la decisión en 15 minutos y tiene cinco minutos desde la verificación
   para promocionar. Sin una aprobación válida la publicación queda
   bloqueada. Para continuar, resuelve la causa y concilia las escrituras
   realizadas. Ante una promoción Stable parcial, sigue el [procedimiento de
   conciliación Stable](releases.es.md#reconciliar-una-promoción-parcial); solicita
   otro despacho del propietario solo si su comprobación previa lo permite.
   Para pausar la publicación, detén los despachos nuevos, cancela las
   ejecuciones de publicación y revisión afectadas, pendientes o en curso, y
   confirma que se han detenido. Conserva las evidencias y mantén disponible
   el workflow auxiliar compartido.

## Ensayo sintético

1. Tras la autorización separada y con los workflows sintéticos disponibles en
   `main`, abre **Settings → Environments** y crea `critical-review-pilot`.
   Configura **Required reviewers** con solo `eXPerience83`, activa **Prevent
   self-review**, desactiva **Allow administrators to bypass configured
   protection rules** y permite solo `main` en **Selected branches and tags**
   (regla de rama, sin regla de etiqueta). Deja sin configurar otras reglas y
   secretos. El propietario inicia el job original. El bot despacha el
   auxiliar, por lo que la prevención de autorrevisión puede seguir activa.
2. En **Actions → CRITICAL review pilot (synthetic Edge) → Run workflow**,
   selecciona `main` y `clean`. Debe mostrar cuatro escrituras simuladas sin
   solicitud auxiliar.
3. Inicia una ejecución nueva con `critical`. En el teléfono, abre el aviso
   de GitHub Actions o entra con el navegador en **Actions → CRITICAL review
   decision**. Revisa los hallazgos, cambios, parches, motivo
   propuesto y plazo en su **Summary**. El enlace abre la ejecución original
   y el artefacto **synthetic-edge-evidence**.
4. Vuelve a la ejecución auxiliar, elige **Review deployments**, selecciona
   `critical-review-pilot` y pulsa **Approve and deploy** con el comentario
   vacío. Para ensayar el rechazo, elige **Reject** sobre una ejecución
   original nueva. La aprobación debe producir cuatro escrituras simuladas y
   un `receipt.json` exacto en **synthetic-edge-decision** del original. El
   rechazo no produce escrituras simuladas. Si se verifica un rechazo nativo,
   el artefacto conserva `rejection.json`. Se conserva el ID auxiliar para
   contrastar el historial nativo de GitHub con el recibo.
5. Repite dejando pasar 15 minutos sin decidir y después cancelando el original
   con la solicitud auxiliar pendiente. En ambos casos debe haber cero
   escrituras simuladas. La limpieza intenta cancelar solo el intento auxiliar
   identificado. Si se pierde el runner o la respuesta del despacho, o falla
   la API, localiza la ejecución auxiliar en Actions y cancélala manualmente si
   sigue pendiente. Una solicitud caducada no puede producir un recibo
   aceptado. Para recuperarte, corrige el fallo e inicia una ejecución nueva.
   **Re-run jobs** no permite reutilizar la aprobación. Para parar el ensayo,
   cancela solo sus ejecuciones sintéticas pendientes y deja de iniciarlas.
   El workflow auxiliar compartido debe seguir disponible para las aprobaciones
   operativas.

## Validación antes de adoptar el piloto

Las pruebas locales usan Trivy y guardas sintéticas y simulan las respuestas de
GitHub. Ejecuta `python3 scripts/test_critical_review_pilot.py` desde la raíz.
Build AMD64 ejecuta la suite y revisa la sintaxis de ambos workflows. Los
resultados locales no comprueban el comportamiento de GitHub. Registra una
prueba real del despacho con `GITHUB_TOKEN` e ID exacto, actor bot, aviso de
revisión y UX en móvil, restricción de rama, bypass desactivado e historial
nativo de aprobación y rechazo con `deployment: false`. Comprueba que una
revisión omitida o rechazada carece de historial aceptable y que un administrador
no puede saltarse la protección configurada. Si algún punto queda pendiente,
mantén pendiente la activación de la revisión nativa para publicación. Mide
también la cola y el sondeo.

Para News Bulletin, reutiliza la vinculación a digest y evidencias
independientes tras comprobar plan y canales de publicación. Para Shift
Manager, evalúa el mecanismo solo para una publicación autorizada. Su CI
privada y la autorización de distribución son cuestiones separadas. GitHub
Free, Pro y Team no ofrecen revisores obligatorios de Environment en repos
privados. Comprueba el plan y la disponibilidad para cualquier destino privado.
Allí puede merecer una evaluación separada un despacho manual acotado. Consulta
la [política común](https://github.com/eXPerience83/eXPerience-DEV/issues/13).

Referencias de GitHub [API de despacho](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event) ·
[eventos con el token del workflow](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow) ·
[API del historial](https://docs.github.com/en/rest/actions/workflow-runs#get-the-review-history-for-a-workflow-run) ·
[environments sin despliegue](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/control-deployments#using-environments-without-deployments) ·
[ajustes y planes de Environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) ·
[revisión y control de bypass](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments).
