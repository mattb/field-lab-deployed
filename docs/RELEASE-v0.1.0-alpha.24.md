# v0.1.0-alpha.24 — Organize existing tags and find untagged footage

- Choose **Organize** beside Tags. Check several tags, enter a group name such as Location, then click **Create group & move**. Repeat for the remaining tags. Undo reverses the last batch.
- Use **…** beside a tag to correct a typo, merge two spellings or delete the tag. Your footage and note text stay in place.
- Find **Untagged** in the sidebar or check **Untagged only** inside a card.
- People opens the selected clip first and retries after a connection drop. Unrelated edits can continue while you name someone.
- Premiere organizes managed Search Bins under the same groups. The backup guide now covers preparing a disk ahead of time and switching offline.

## Updating

Use the [usual update request](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.24/docs/UPDATE.md). From alpha.23 or earlier, preserve the ingest destination, CCC tasks, pairing and pending work. Reload the Library. Update existing Premiere panels to 0.1.13 and reopen the paired project. Premiere 25.6.6 can stay installed. The project adds tag tables on first use. Existing tags start ungrouped. This update needs no new models or shoot-wide reindex. Read intervening changelog entries if skipping releases. Rolling back software leaves edits and saved project changes in place.

## Verification

Chrome trials covered a 5,000-clip test library, server restart, concurrent edits and organizing existing tags. [Premiere 25.6.6 trials](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.24/docs/PREMIERE-NATIVE-VALIDATION.md#library-groups-and-tag-edits-in-premiere-2566) covered new and upgraded projects, with an editor’s cut and moved bin preserved. A legacy empty replacement bin with the same name and location can be mistaken for a managed bin. An editor-moved Search Bin can still show old results after a tag is deleted. Verify Adobe registration and a fresh project save on the recipient Mac.
