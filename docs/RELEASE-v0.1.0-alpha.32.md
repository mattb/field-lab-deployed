# v0.1.0-alpha.32 — Recover space after interrupted transfers

## Recover space after repeated or interrupted transfers

- Open **Duplicates** once OffShoot finishes. Field Lab checks dated card folders, including recordings that never reached the Library. It can find matching camera previews left behind by an earlier cleanup.
- Review **Recordings**, **Camera previews** and **Empty files** separately. Selecting a recording includes its matching preview. Uncheck any file you want to keep. Empty files qualify only with evidence of a failed transfer and a corresponding nonempty file.
- Choose **Delete … permanently** to remove the checked files. Field Lab compares every nonempty copy byte for byte with its retained original. The update itself deletes nothing.
- To investigate one day offline, choose **Check duplicates on disk** beside **Export diagnostics**. You can save the findings with or without example file paths. The check leaves your footage untouched.

## Updating

Use the [usual update request](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.32/docs/UPDATE.md) and reload the Library. Keep Premiere panel 0.1.20. No new models, reindex, ingest changes or backup configuration changes are needed from alpha.31. Rolling back cannot restore files you chose to delete.

## Verification

Chrome and server tests used 227 small synthetic files across three card folders. Full cleanup removed 99 identical copies and 15 empty files. All 113 survivors matched their original paths and contents after restart. Selective cleanup removed only the chosen files. The field drive still needs its own scan. Space recovered depends on the files present and the filesystem.
