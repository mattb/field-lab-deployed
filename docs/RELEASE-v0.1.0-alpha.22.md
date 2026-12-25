# v0.1.0-alpha.22 — Delete selected duplicates while indexing continues

The Library can now remove selected duplicates while AI analysis runs. A new card arriving during cleanup no longer cancels an unrelated selection. Field Lab checks each selected copy byte for byte against the original before removing it.

The Library shows elapsed time, how many copies it removed and how much space they occupied. If cleanup stops, the Library checks the list once and keeps the remaining unchanged selections. It never retries deletion automatically. **Export diagnostics** now includes recent cleanup results without filenames.

## Updating

Follow [the update instructions](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.22/docs/UPDATE.md) and reload open Library tabs. From alpha.21, keep Premiere panel 0.1.11. From earlier releases, read all intervening changelog entries and follow the target manifest for existing panels. Preserve the current ingest destination, Premiere pairing, queue, OffShoot settings and CCC tasks.

This change requires no new models, storage migration, schema change or reindex. The existing multi-primary compatibility requirements still apply. Rolling back the software cannot restore deleted files.

## Verification

Local testing passed 161 backend tests and 102 viewer tests. Chrome against a temporary Library with simulated AI analysis removed only the two selected copies out of 110. Tests also covered interrupted operations, changing files and concurrent requests. The field laptop still needs verification after deployment. Do not delete production footage as an installation test.
