# v0.1.0-alpha.27 — Quieter Premiere updates

The Library and Premiere panel show what synced and when it saved. You can leave unchanged clips alone. Choose **Details** in either place to look up a clip. If sync pauses and needs your help, the next step stays visible.

## Updating

Use the [usual update request](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.27/docs/UPDATE.md). Save your work and quit Premiere for the panel update to 0.1.15. Reload the Library, reopen your existing project in Premiere 25.6.6 and choose **Window → UXP Plugins → Field Lab**. Leave automatic sync on.

No re-pairing or reindexing is needed. The update keeps your edits, queued work, ingest destination and CCC tasks. It changes how sync results are displayed. It leaves existing clip links alone.

## Verification

Chrome and simulated panel tests covered a save with 671 clips synced and 264 left unchanged. Check the installed panel and the next confirmed save on the recipient Mac.
