# v0.1.0-alpha.12 — ingest drive recovery

On the production laptop, use the usual update request.

```text
Update this laptop's Field Lab installation from https://github.com/mattb/field-lab-deployed
```

Field Lab uses the configured volume name for routine ingest and indexing. Each ingest drive needs a unique name under `/Volumes`. Field Lab checks that the name belongs to a mounted filesystem and that the shoot folder is on it. Explicit setup and cutover still check UUIDs.

When the drive is absent, AI Indexer asks you to connect it. When the drive is mounted but the shoot folder is unavailable, it asks you to check the folder in Finder. You can leave the window open while Field Lab checks again. The indexer resumes queued work when the folder becomes available. OffShoot transfer verification still determines which ingests can be indexed.

The update follows [the preservation procedure](MULTI-PRIMARY-ADOPTION.md) and refreshes the Desktop shortcuts. It retains the configured ingest path, CCC tasks, Backup binding and existing queues. Upgrading from alpha.11 needs no new model weights, data migration or reindex. For older installations, read the intervening [changelog](../CHANGELOG.md) and apply only this release's manifest. If you need to roll back to alpha.11, follow the normal stopped-service rollback procedure.

Local validation covered a disposable macOS disk image, queue recovery after reconnect, and opening the indexer status endpoint with the project offline. Physical ingest and backup verification on the production laptop are separate checks.
