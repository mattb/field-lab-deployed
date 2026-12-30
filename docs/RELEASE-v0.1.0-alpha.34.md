# v0.1.0-alpha.34 — Missing Premiere transcripts

When a clip reaches Premiere before its transcript, Field Lab can now fill in the words later. A transcript that needs another attempt no longer holds up notes and markers. Field Lab preserves corrections made in Premiere.

## Update and check

1. Save your work and quit Premiere. Use the [usual update](UPDATE.md) including panel 0.1.22.
2. Reopen your existing project. Choose **Window → UXP Plugins → Field Lab** and leave automatic sync on. Field Lab requests a catch-up sync for earlier transcript read failures.
3. After the next save, double-click an affected clip in the Project panel and check **Text → Transcript**. If words are missing, use **Export diagnostics** in the Library.

No new models, schema migration or full reindex from alpha.33. Earlier installations follow the same update guide. Keep existing pairing, footage, OffShoot and CCC settings. Rolling back software leaves saved project changes in place. Older Premiere versions that cannot confirm an empty transcript may leave it pending.

In our [1,000-clip Premiere 2027 test](PREMIERE-PRODUCTION-VALIDATION.md), all 156 late transcripts arrived. A manual correction survived reopening and another sync. Check the actual field project after updating.
