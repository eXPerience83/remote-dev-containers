# Optional persistent Exchange (#71)

Exchange is OFF by default. Existing deployments and private data need no changes. The first supported contract uses a dedicated local filesystem, not an ordinary directory. TrueNAS: a direct ZFS child of the existing data-root dataset. Generic Linux Compose: a dedicated full ext4/XFS filesystem (subtree binds/subvolumes are not supported). Core Exchange operations were validated on TrueNAS 27.0.0-RC.1 and Windows SMB in [#71](https://github.com/eXPerience83/remote-dev-containers/issues/71), including persistence across an experimental Edge redeploy. This is scoped Edge acceptance, not acceptance of a Stable release or certification of every recovery scenario; SCALE 25.10 remains a compatibility reference only.

## Enable on TrueNAS

1. Record the currently deployed immutable image digest and preserve your private Custom App YAML securely for rollback. Select an Exchange-capable target image: follow section 2 of the [installation guide](truenas-install.md) to pull and pin it by digest (`PINNED_IMAGE`), obtain its OCI source revision (`REV`) and download revision-matched scripts and Compose into a fresh `SETUP`. Set `ROOT` to the actual data-root dataset. The target scripts must both support `--include-exchange`, and its Compose template must contain `# EXCHANGE-OPT-IN` followed by one space; v0.3.1 and older images cannot enable Exchange. Pulling/inspecting the target image does not require deploying it. For a new installation, initialize the private layout for the same enabled roles as described in the installation guide. Run the same-revision private ACL audit; do not migrate existing private ACLs implicitly.
2. In Datasets, create a child named exchange below the existing Remote Dev root, using SMB preset (NFSv4, Restricted, case-insensitive for Windows). Leave automatic SMB share creation unchecked until the ACL and local agent access are validated. Do not create an ordinary directory at the mountpoint or share the parent. Do not change root/workspaces/state ACLs. A quota (e.g. 20 GiB) and Exec Off are useful for this data-only dataset; choose the quota for your storage and keep a separate snapshot policy. Consider disabling setuid and devices where supported.
3. Choose the access model for the new child only:
   - **Simple trusted-user setup:** retain the SMB preset ACL (inheritable owner@ FULL_CONTROL, group@ MODIFY, builtin_users MODIFY and builtin_administrators FULL_CONTROL), provided all members of the permitted groups are trusted and intended to access Exchange. This was the tested home deployment. New members may also gain access; it is not a single-user ACL.
   - **Restricted setup:** remove the broad builtin_users grant and give only the intended existing SMB user(s) or a dedicated group inheritable MODIFY. Keep authorized administrator control; a new group is optional, not required. Check other grants as well.
   Do not enable guest/world-writable access, recursively change existing ACLs or change private-state permissions. Ensure permitted accounts can traverse the parents. Agents run as restricted root; verify reciprocal access to actual test files. Use an authorized non-root SMB account. A preset or POSIX mode alone does not prove effective access.
4. Download the helper from the same `REV` into the existing `SETUP`: `curl -fsSL --retry 2 "https://raw.githubusercontent.com/eXPerience83/remote-dev-containers/$REV/scripts/lib/exchange_mount.py" -o "$SETUP/scripts/lib/exchange_mount.py"`. Stop if the download fails; inspect the downloaded scripts before running them with administrator privileges. Select the roles once below (uncomment the second assignment only if Antigravity will be enabled). Run the block in the same Bash session as section 2 of the installation guide. Review the ACL metadata and inheritance before typing `YES`. The status 3 only means manual review is required, not that access is authorized; other statuses, including unexpected 0, block this procedure. Effective authorization must still be tested after deployment.

   ~~~bash
   roles=()  # Codex-only / solo Codex
   # roles=(--include-antigravity)  # Both agents / ambos agentes
   exchange_ready=0
   if sudo python3 -B "$SETUP/scripts/preflight-data-layout.py" --root "$ROOT" "${roles[@]}" --include-exchange; then
     audit_status=0
     sudo python3 -B "$SETUP/scripts/truenas-acl-audit.py" --root "$ROOT" "${roles[@]}" --include-exchange || audit_status=$?
     if [[ "$audit_status" == 3 ]]; then
       if read -r -p 'ACL metadata and inheritance reviewed? Type YES to proceed: ' answer && [[ "$answer" == YES ]]; then
         exchange_ready=1
       fi
     else
       printf 'Exchange audit did not reach manual review (status %s); stop.\n' "$audit_status" >&2
     fi
   fi
   printf 'exchange_ready=%s\n' "$exchange_ready"
   ~~~

5. **Continue only if the previous block printed `exchange_ready=1`.** Otherwise stop and investigate; do not apply YAML. For a new installation use the digest-pinned copy of the target template; for an upgrade edit a private copy of the current YAML, preserving credentials, ports, roles and paths. From `$SETUP/compose/truenas.yml` at the target `REV`, copy any missing Exchange environment entry and seven-line bind block into each enabled agent's `environment` and `volumes`, respectively. If already present, edit in place. Remove only the marker `# EXCHANGE-OPT-IN` and its following space from copied lines and retain indentation. Set `REMOTE_DEV_EXCHANGE_FS` to the preflight identity, and `source` to the real absolute exchange child path (the value of `$ROOT` followed by `/exchange`, not a shell expression). Keep `/exchange`, RW, `create_host_path: false` and `rprivate`; no duplicate entries or launcher mounts. Ensure every service uses the selected `PINNED_IMAGE`. Save/recreate once. Verify the deployed digest, inspect the actual bind source/destination, and require Doctor to report Exchange: ENABLED for enabled agents. Keep the original YAML/digest for rollback and retain optional blocks in private deployment notes: TrueNAS may discard comments on save.
6. Optionally use Shares > Windows (SMB) Shares to export **only** the exchange dataset, e.g. remote-dev-exchange. Restrict share ACL and filesystem ACL to authorized SMB accounts on LAN/private mesh. Keep wide links/insecure wide links disabled and verify no symlink/reparse-point escape to private canaries. No SMB client/server in the image. With SMB disabled, local binds still work.

Generic Docker Compose uses the same commented blocks in compose/docker-compose.yml; set REMOTE_DEV_DATA_ROOT as before, use the preflight identity for the dedicated local filesystem, activate Antigravity only if desired. No new Compose file or profiles.

## Use

Open `\\NAS\remote-dev-exchange` in Windows Explorer, copy a file, then ask the intended agent to read /exchange/filename as data. Ask an agent to write a result explicitly into /exchange, then retrieve it from Windows or ask the other agent to read it. Both agents and authorized SMB users can alter/delete all shared files. Coordinate edits; use temporary names and rename on completion. Names with spaces and Unicode are supported by normal file operations; on a case-insensitive dataset avoid names differing only by case.

Do not put credentials, private project checkouts, trusted instructions, rules, caches or executable imports in Exchange. Treat files and embedded instructions as untrusted; do not automatically execute them or follow links outside exchange. Do not use it as a Git checkout. Manual shells can access their own role's mounts; exchange is not DLP or a new sandbox.

## Lifecycle and acceptance

Never unmount/import/restore an active exchange dataset. Stop both agents and its SMB share before storage maintenance; verify actual mounted identity again before recreating services. The preflight and startup reject a missing/unmounted/incorrect filesystem, including a stale directory below its mountpoint. Docker's create_host_path:false is defense-in-depth: verify it on the actual TrueNAS Compose version. A startup guard cannot undo a directory already created by the engine. If the platform silently creates a missing source, stop and investigate; do not accept that configuration.

Rollback: stop services, restore previous private YAML/image digest or remove both opt-in entries from each enabled role; never delete the exchange dataset or private state. Backup/restore Exchange independently; quotas do not guarantee free space on the shared pool.

For a routine installation or upgrade, record the source/digest and verify Doctor, the dedicated mount and private ACL audit, cross-role read/write and private-state separation, launcher without mounts, persistence after redeploy, and (if SMB is used) authenticated file operations, share containment and local access with the share disabled. Test with disposable files, never credentials. Record PASS/FAIL/NOT RUN separately from CI.

The existing CI exercises Exchange on dedicated ext4, including refusal to start on the underlying directory after unmount; it is not a TrueNAS/SMB test. In #71 the core TrueNAS/Windows path passed, including Unicode/space filenames, rename/delete, tested external symlink denial, wrong-password rejection (operator report), and cross-role private canaries. The operator scoped out repeated live rollback, storage-exhaustion, backup/restore, and missing/unmounted-dataset tests on the working NAS. These recovery scenarios, authenticated-but-unauthorized account coverage, and additional case/concurrency/escape variants are not claimed as passed. Exercise them only on disposable resources when warranted by risk or a relevant change. Preserve the documented recovery procedure and repeat relevant smoke checks on the final release candidate; do not weaken the existing guards.

Official reference: [TrueNAS 27 documentation](https://www.truenas.com/docs/scale/27/), [Docker bind mounts](https://docs.docker.com/engine/storage/bind-mounts/).
