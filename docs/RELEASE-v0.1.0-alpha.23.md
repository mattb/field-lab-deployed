# v0.1.0-alpha.23 — Keep edits intact as footage arrives

- Premiere remembers moved and renamed clips after an interrupted import. Clips you removed stay out when their files come back.
- The Library shows unique video time and total time including copies. It flags incomplete transfers while other cards continue indexing.
- Rapid tag corrections survive switching clips. Undo targets the right notes and tags after you return.
- People remembers your naming and separation decisions. Search makes room for distinct results. Chat distinguishes speakers, appearances and mentions.
- A late microphone can add dialogue without repeating existing lines. DJI 360 clips can use a matching LRF on the same drive after duplicate cleanup.
- Desktop Backup follows the current drive after a switch. New dedicated CCC tasks use mirroring for included folders. Existing tasks keep their settings.
- Offline service recovery works even after clearing the download cache.

## Updating

Use the [normal update](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.23/docs/UPDATE.md). Save and quit Premiere for installation of panel 0.1.12. Keep Premiere 25.6.6. Reload open Library tabs after updating. Open the existing project in Premiere, choose **Window → UXP Plugins → Field Lab**, and leave automatic sync on to let queued changes finish.

From alpha.22 or earlier, preserve the ingest destination, OffShoot and CCC settings, edits, pairing and queue. Read intervening changelog entries when skipping releases. No new models, schema migration or whole-shoot reindex are needed. Existing multi-primary compatibility requirements apply. Rolling back software cannot undo saves or restore removed footage.

## Verification

A disposable Premiere 25.6.6 project retained a three-shot edit through an interrupted import, clip moves, removal and four saved revisions. Chrome exercised 64 clip switches in a 1,940-file Library. The compiled Backup app used a simulated runner. Check the installed panel and the next actual save on the recipient laptop. No production deletion is needed to test this update.
