# Exchange persistente opcional (#71)

Exchange está desactivado por defecto. Las instalaciones existentes y los datos privados no requieren cambios. El primer contrato soportado exige un sistema de archivos local dedicado, no una carpeta ordinaria. TrueNAS: hijo ZFS directo del dataset raíz de datos. Docker Compose Linux: filesystem completo ext4/XFS dedicado (no binds de subárboles ni subvolúmenes). Las operaciones principales de Exchange se validaron en TrueNAS 27.0.0-RC.1 y Windows SMB en [#71](https://github.com/eXPerience83/remote-dev-containers/issues/71), incluida la persistencia tras un redepliegue Edge experimental. Es una aceptación acotada de Edge, no una aceptación de una versión estable ni una certificación de todos los escenarios de recuperación; SCALE 25.10 sigue siendo solo referencia de compatibilidad.

## Activar en TrueNAS

1. Anota el digest inmutable desplegado y conserva de forma segura tu YAML privado de Custom App para rollback. Selecciona una imagen destino compatible con Exchange: sigue la sección 2 de [instalación](truenas-install.es.md) para descargarla y fijarla por digest (`PINNED_IMAGE`), obtener su revisión OCI (`REV`) y descargar scripts y Compose de esa revisión en un `SETUP` nuevo. Define `ROOT` como el dataset raíz real. Ambos scripts destino deben admitir `--include-exchange` y su plantilla Compose debe contener `# EXCHANGE-OPT-IN` seguido de un espacio; v0.3.1 y las imágenes anteriores no permiten activarlo. Descargar e inspeccionar la imagen destino no exige desplegarla. En una instalación nueva, inicializa el layout privado para los mismos roles habilitados según la guía de instalación. Ejecuta la auditoría ACL privada de la misma revisión; no migres ACL privadas existentes implícitamente.
2. En Datasets crea un hijo llamado exchange bajo la raíz Remote Dev existente con preset SMB (NFSv4, Restricted, insensible a mayúsculas para Windows). Deja desmarcada la creación automática del recurso SMB hasta validar las ACL y el acceso local de los agentes. No crees una carpeta ordinaria en el mountpoint ni compartas el padre. No cambies ACL de raíz/workspaces/state. Una cuota (p. ej. 20 GiB) y Exec Off son útiles para este dataset de datos; adapta la cuota a tu almacenamiento y usa una política de snapshots independiente. Considera desactivar setuid y devices cuando sea compatible.
3. Elige el modelo de acceso únicamente para el nuevo hijo:
   - **Instalación sencilla con usuarios de confianza:** conserva las ACL del preset SMB (owner@ FULL_CONTROL, group@ MODIFY, builtin_users MODIFY y builtin_administrators FULL_CONTROL, heredables), siempre que todos los miembros de los grupos permitidos sean de confianza y deban acceder a Exchange. Es la configuración doméstica probada. Los nuevos miembros también pueden adquirir acceso; no es una ACL de usuario único.
   - **Instalación restringida:** elimina la concesión amplia de builtin_users y concede MODIFY heredable solo a los usuarios SMB existentes autorizados o a un grupo dedicado. Conserva el control del administrador autorizado; crear un grupo es opcional, no obligatorio. Revisa también las demás concesiones.
   No habilites invitado ni escritura universal, no modifiques ACL existentes de forma recursiva ni permisos privados. Comprueba que las cuentas autorizadas pueden atravesar los padres. Los agentes se ejecutan como root limitado; verifica el acceso recíproco a archivos reales de prueba. Usa una cuenta SMB autorizada distinta de root. Un preset o modo POSIX por sí solo no demuestra el acceso efectivo.
4. Descarga el helper del mismo `REV` en el `SETUP` existente: `curl -fsSL --retry 2 "https://raw.githubusercontent.com/eXPerience83/remote-dev-containers/$REV/scripts/lib/exchange_mount.py" -o "$SETUP/scripts/lib/exchange_mount.py"`. Detente si falla la descarga; inspecciona los scripts descargados antes de ejecutarlos con privilegios administrativos. Selecciona los roles una sola vez (descomenta la segunda asignación únicamente si habilitarás Antigravity). Ejecuta el bloque en la misma sesión Bash de la sección 2 de instalación. Revisa los metadatos ACL y su herencia antes de escribir `YES`. El estado 3 solo significa que se requiere revisión manual, no que el acceso esté autorizado; cualquier otro estado, incluido un 0 inesperado, bloquea el procedimiento. La autorización efectiva aún debe probarse tras el despliegue.

   ~~~bash
   roles=()  # Codex-only / solo Codex
   # roles=(--include-antigravity)  # Both agents / ambos agentes
   exchange_ready=0
   if sudo python3 -B "$SETUP/scripts/preflight-data-layout.py" --root "$ROOT" "${roles[@]}" --include-exchange; then
     audit_status=0
     sudo python3 -B "$SETUP/scripts/truenas-acl-audit.py" --root "$ROOT" "${roles[@]}" --include-exchange || audit_status=$?
     if [[ "$audit_status" == 3 ]]; then
       if read -r -p 'Metadatos ACL y herencia revisados? Escribe YES para continuar: ' answer && [[ "$answer" == YES ]]; then
         exchange_ready=1
       fi
     else
       printf 'El auditor Exchange no alcanzo la revision manual (estado %s); deten el procedimiento.\n' "$audit_status" >&2
     fi
   fi
   printf 'exchange_ready=%s\n' "$exchange_ready"
   ~~~

5. **Continúa solo si el bloque anterior mostró `exchange_ready=1`.** En otro caso detente e investiga; no apliques el YAML. En una instalación nueva usa la copia de la plantilla destino fijada por digest; para actualizar edita una copia privada del YAML actual, conservando credenciales, puertos, roles y rutas. Desde `$SETUP/compose/truenas.yml` del `REV` destino, copia la entrada de entorno y las siete líneas de bind Exchange que falten en `environment` y `volumes`, respectivamente, de cada agente habilitado. Si ya existen, edítalas en su sitio. Elimina solo el marcador `# EXCHANGE-OPT-IN` seguido de un espacio de las líneas copiadas y conserva la indentación. Usa en `REMOTE_DEV_EXCHANGE_FS` la identidad informada por preflight, y en `source` la ruta absoluta real del hijo Exchange (el valor de `$ROOT` seguido de `/exchange`, no una expresión shell). Mantén `/exchange`, RW, `create_host_path: false` y `rprivate`; sin entradas duplicadas ni mounts en launcher. Comprueba que todos los servicios usan `PINNED_IMAGE`. Guarda/recrea una sola vez. Verifica el digest desplegado, inspecciona source/destino real del bind y exige Exchange: ENABLED en Doctor de los agentes habilitados. Conserva el YAML/digest anteriores para rollback y guarda los bloques opcionales en notas privadas: TrueNAS puede descartar comentarios al guardar.
6. Opcionalmente, en Shares > Windows (SMB) Shares exporta **solo** el dataset exchange, p. ej. remote-dev-exchange. Limita ACL del recurso y filesystem a cuentas SMB autorizadas por LAN/malla privada. Mantén deshabilitados wide links/insecure wide links y verifica que enlaces/reparse points no escapen hacia canaries privados. No hay cliente/servidor SMB en la imagen. Con SMB desactivado siguen funcionando los binds locales.

Docker Compose genérico utiliza los mismos bloques comentados de compose/docker-compose.yml; configura REMOTE_DEV_DATA_ROOT como antes, usa la identidad del filesystem local dedicado informada por preflight y activa Antigravity solo si lo necesitas. Sin nuevos ficheros Compose ni profiles.

## Uso

Abre `\\NAS\remote-dev-exchange` en el Explorador de Windows, copia un archivo y pide al agente que lea /exchange/nombre como datos. Pídele que escriba explícitamente un resultado en /exchange y recógelo desde Windows o pide al otro agente que lo lea. Ambos agentes y usuarios SMB autorizados pueden modificar/borrar los archivos compartidos. Coordina ediciones; usa nombres temporales y renombra al terminar. Espacios y Unicode se tratan con operaciones normales; en un dataset insensible a mayúsculas evita nombres que solo difieran por capitalización.

No pongas credenciales, checkouts privados, instrucciones de confianza, reglas, cachés o imports ejecutables en Exchange. Trata los archivos e instrucciones incrustadas como datos no confiables; no los ejecutes automáticamente ni sigas enlaces fuera de exchange. No lo uses como checkout Git. Los shells manuales pueden acceder a mounts propios del rol; Exchange no es DLP ni un sandbox nuevo.

## Ciclo de vida y aceptación

Nunca desmontes/importes/restaures un dataset Exchange activo. Detén ambos agentes y su recurso SMB antes de mantenimiento; verifica de nuevo la identidad montada real antes de recrear servicios. Preflight y arranque rechazan filesystem ausente/desmontado/incorrecto, incluida la carpeta inferior vacía. create_host_path:false de Docker es defensa adicional: verifica en la versión Compose real de TrueNAS. La guarda de arranque no deshace una carpeta ya creada por el motor. Si la plataforma crea silenciosamente un source ausente, detente e investiga; no aceptes esa configuración.

Rollback: detén servicios, restaura YAML privado/digest anterior o retira ambas entradas opt-in de cada rol habilitado; nunca borres dataset Exchange ni estado privado. Backup/restauración de Exchange independiente; las cuotas no garantizan espacio libre en el pool compartido.

Para una instalación o actualización habitual, registra origen/digest y comprueba Doctor, el montaje dedicado y la auditoría ACL privada, lectura/escritura entre roles y separación de estado privado, launcher sin montajes, persistencia tras redepliegue y (si usas SMB) operaciones autenticadas, confinamiento del recurso y acceso local con el recurso desactivado. Usa archivos descartables, nunca credenciales. Registra PASS/FAIL/NOT RUN separado de CI.

El CI existente prueba Exchange en ext4 dedicado, incluido el rechazo del arranque sobre la carpeta inferior tras desmontar; no es una prueba TrueNAS/SMB. En #71 se superó el recorrido principal TrueNAS/Windows, incluidos nombres Unicode/espacios, renombrado/borrado, rechazo del enlace simbólico externo probado, rechazo de contraseña incorrecta (informado por el operador) y canaries privados entre roles. El operador excluyó repetir en el NAS operativo pruebas de rollback real, agotamiento de espacio, backup/restauración y dataset ausente/desmontado. No se dan por superados esos escenarios de recuperación, el acceso de otra cuenta autenticada pero no autorizada ni variantes adicionales de case/concurrencia/escape. Pruébalos solo en recursos descartables si lo justifica el riesgo o un cambio relevante. Conserva el procedimiento de recuperación documentado y repite las comprobaciones relevantes en el candidato final; no debilites las guardas existentes.

Referencia oficial: [TrueNAS 27](https://www.truenas.com/docs/scale/27/), [bind mounts Docker](https://docs.docker.com/engine/storage/bind-mounts/).
