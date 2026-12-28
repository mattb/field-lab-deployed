# v0.1.0-alpha.25 — Find people in Premiere and catch typos as you tag

- Open **People** on a clip to add someone by name, even when goggles or a mask hide their face. After sync, open **Field Lab → People** in Premiere’s Project panel to find their clips.
- People and Tags suggest existing spellings while you type. Under **Possible duplicates**, choose which spelling to keep or leave the entries separate. You can undo a merge.
- Adding a tag clears **Untagged** immediately. You can move to the next clip while tags save. Reopening a clip resumes an interrupted draft.

## Updating

Use the [usual update request](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.25/docs/UPDATE.md). Reload the Library and update existing Premiere panels to 0.1.14. Reopen your paired project in Premiere 25.6.6 and choose **Window → UXP Plugins → Field Lab**. Leave automatic sync on and check for a fresh save.

The update keeps existing names, groups, edits, pending work, ingest destination and CCC tasks. The Library adds storage for manual People links on first use. No new models or footage reindex are required. Read intervening changelog entries if skipping releases. Rolling back software leaves saved edits in place.

## Verification

[Premiere 25.6.6 trials](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.25/docs/PREMIERE-NATIVE-VALIDATION.md) covered saved and reopened projects, namesakes, merges and Undo. The installer checksum now comes directly from the packaged panel. Verify registration and a fresh save on the recipient Mac.
