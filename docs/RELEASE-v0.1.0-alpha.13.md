# Field Lab v0.1.0-alpha.13 — review clips while AI catches up

On the field laptop, wait for a break between transfers and backups. Paste this into Codex while online.

```text
Update this laptop’s Field Lab installation from https://github.com/mattb/field-lab-deployed
```

Open **Field Lab Library** on the Desktop. Verified cards appear as Field Lab lists the files. You can watch browser-compatible footage and write notes while analysis runs. The paired Premiere panel can import clips once durations are available and add AI metadata later. Keep automatic sync on.

- **Notes** saves as you type. Leave both times blank for a whole clip. Use **Set in** and **Set out** for a range. To copy notes and tags, select the first and last following clips with Shift. **Undo last copy** reverses the batch if those edits are still current.
- **People** suggests names as you type. Choose an existing person to combine their records. You can undo a merge in People history.
- Identical footage appears once per drive. Expand the locations under the title for all paths. **Duplicates** offers a separate permanent cleanup after indexing. It retains the earliest ingest, compares files byte for byte and protects paths in Field Lab’s Premiere history. Manual imports in other projects are invisible to Field Lab. Cleanup changes the card folders and bypasses Trash.
- If something stalls, use **Export diagnostics** in the Library. See [field operations](OPERATIONS.md#working-while-ai-catches-up).

## Updating and recovery

From alpha.12, no new model downloads, full reindex or Premiere pairing are needed. Keep existing project databases, backups, queues and journals. Field Lab adds tables for early edits and retry history and reuses unchanged results. Allow room for the growing index. From earlier releases, read the intervening [changelog](../CHANGELOG.md). Apply only this release’s [preservation procedure](MULTI-PRIMARY-ADOPTION.md). It leaves ingest destinations, OffShoot settings, CCC tasks and the Backup shortcut binding intact.

After interruption, reconnect the drive and let the indexer reconcile before resuming cleanup. Earlier versions cannot reconcile pending early edits or interrupted cleanup. Resolve these first and follow the stopped-service rollback procedure. A software rollback cannot restore deleted duplicates.

Local checks used disposable media, browser playback, lost save replies, interrupted writes and simulated model failure. Premiere bridge tests exercised request generation and the adapter contract. Confirm real media playback and a saved Premiere revision on the field laptop.
