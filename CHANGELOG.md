# Field Lab changelog

Read the entries after the installed version through the selected target before updating. Version boundaries below were checked against Git commits, remote tag targets and published GitHub release metadata; dates for published releases use America/Los_Angeles. A withdrawn draft is not an install target. Detailed historical documents may describe development evidence rather than recipient-machine acceptance.

## v0.1.0-alpha.36 — 2026-12-31

[Release notes](docs/RELEASE-v0.1.0-alpha.36.md) · [Changes since alpha.35](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.35...v0.1.0-alpha.36)

- Panel 0.1.23 checks changed People and Tag Search Bins before saving and avoids rewriting hundreds of clips for a stale search index.
- The Library checks the saved project in the background and offers [Repair Premiere search](docs/OPERATIONS.md#repair-premiere-search) when needed. A requested rebuild keeps a project backup and sets aside this project's search data.
- Update existing panels, keep the pairing and reload the Library. No new models, database migration or media scan from alpha.35. Software rollback leaves Premiere saves and backups intact.

## v0.1.0-alpha.35 — 2026-12-30

[Release notes](docs/RELEASE-v0.1.0-alpha.35.md) · [Changes since alpha.34](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.34...v0.1.0-alpha.35)

- [Export diagnostics](docs/OPERATIONS.md#export-diagnostics) checks the paired Premiere project’s saved People and Tag bins offline. It includes the last recorded panel counts and observations of the local metadata cache. No Premiere launch, panel change, sync or media scan required.
- From alpha.34 keep panel 0.1.22. Older installations follow the [update guide](docs/UPDATE.md). No model downloads, database changes or reindex. Rolling back removes this diagnostic section. Tested locally on saved Premiere 27 project copies. Field laptop cache behavior remains unverified.

## v0.1.0-alpha.34 — 2026-12-30

[Release notes](docs/RELEASE-v0.1.0-alpha.34.md) · [Changes since alpha.33](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.33...v0.1.0-alpha.34)

- Update existing Premiere panels to 0.1.22 and reopen the paired project. Field Lab automatically revisits earlier transcript read failures, fills empty clips where Premiere confirms absence, and preserves editor corrections. Notes and markers can sync independently.
- From alpha.33, reuse models and analysis with no new model storage, schema change or full reindex. Earlier versions follow [Update](docs/UPDATE.md). Keep OffShoot and CCC settings. Software rollback leaves saved project edits in place.
- The [local Premiere 2027 trial](docs/PREMIERE-PRODUCTION-VALIDATION.md) recovered 156 of 156 late transcripts. Verify the recipient’s project separately.

## v0.1.0-alpha.33 — 2026-12-30

[Release notes](docs/RELEASE-v0.1.0-alpha.33.md) · [Changes since alpha.32](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.32...v0.1.0-alpha.33)

- Update existing Premiere panels to 0.1.21. Keep the current pairing, ingest destination and CCC tasks. No new models, database migration or full reindex required from alpha.32. Rolling back software leaves saved Premiere changes in place.

- Premiere updates Search Bins when you remove the last tag or person from a clip. When an older save reported missing or extra matches, the Library queues a fresh sync automatically. Open the same project with the updated Field Lab panel and automatic sync on. No re-pairing or media reindex is needed.
- If Premiere still misses matches after saving, Field Lab asks it to refresh the affected clips once and checks the actual results again. Export diagnostics includes the repair counts. The [Premiere 2027 trial](docs/PREMIERE-PRODUCTION-VALIDATION.md#premiere-2700-search-bins) describes the limits of local verification.

## v0.1.0-alpha.32 — 2026-12-29

[Release notes](docs/RELEASE-v0.1.0-alpha.32.md) · [Changes since alpha.31](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.31...v0.1.0-alpha.32)

- **Duplicates** checks dated folders for identical recordings outside the index, matching camera previews and empty files from failed transfers. Only checked files are removed when the editor chooses permanent deletion.
- **Check duplicates on disk** investigates one folder offline and can include results in a diagnostic export. Example file paths are optional.
- Reload the Library. Preserve panel 0.1.20, backups, ingest configuration and existing analysis. No new models, database migration or reindex from alpha.31. Do not run cleanup during deployment. A rollback cannot undo deletions.
- Local Chrome tests with 227 synthetic files verified full and selective cleanup after restart. Interruption and changed-file tests used disposable folders. Confirm the actual list on the field laptop.

## v0.1.0-alpha.31 — 2026-12-29

[Release notes](docs/RELEASE-v0.1.0-alpha.31.md) · [Changes since alpha.30](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.30...v0.1.0-alpha.31)

- In the Library, open **Tags → Missing tags** for the current volume view, or **Missing tags in this folder** for a day or card. Pick **Groups to check**. The browser remembers the choice for this project and volume view. Each file appears once if any checked group is missing. **Untagged** still means no tags at all.
- Fill a gap in the checklist or open a thumbnail to watch and tag one clip at a time. **Undo** reverses the last checklist addition during review. Reload open tabs after updating. Uses existing tags with no database changes, model downloads or reindex. Rolling back leaves saved tags in place.
- Tested on a disposable Library in Chrome with Lake Bonney footage and a 1,000-clip project, including delayed saves, Undo, reload and returning to a long list. Field laptop acceptance pending.

- The Library checks both the camera counter and the recorded timecode tone. A bad section of tone no longer rules out the whole take. When clocks disagree, Field Lab checks the sound before adding a mic to the transcript or a new synced take. It can correct offsets up to 15 seconds when the recordings overlap and share enough sound.
- Under **Possible matches**, listen to an uncertain recording or choose **Set up link** to adjust its start. Saved manual links and unlinks take priority. Export diagnostics includes clock differences and match evidence without recording names or absolute times in the audio report.
- After updating, reload the Library and leave the ingest drives connected. Older unmatched takes and unconfirmed offsets are checked in the background. No full AI reindex or new media copies.
- Revised alpha.31 replaces panel 0.1.19 from the initial release at `714e24a` with 0.1.20. Update the panel before resuming sync. In **Field Lab → Synced Takes**, look for **Synced · Corrected** when an existing microphone’s offset changes. Further corrections get a number. Existing sequences keep their names, edits, mix and previous timing.
- Tested locally with four DJI WAVs and a Ninja MOV, simulated clock faults, a browser against the Library server and Premiere snapshot export. In Premiere 2027 the packaged panel saved a corrected sequence with four separate mic tracks and preserved the original cuts and mute. Field recordings still need confirmation. To roll back, restore the previous application and reload the Library. Its older matching rules apply on catalog rebuild.

## v0.1.0-alpha.30 — 2026-12-29

[Release notes](docs/RELEASE-v0.1.0-alpha.30.md) · [Changes since alpha.29](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.29...v0.1.0-alpha.30)

- Reload open Library tabs after updating. No reindexing or changes to the shoot, CCC or Premiere panel 0.1.19 are required.
- Library timestamps use the laptop’s time zone, including daylight saving on the recording date. Ingest folder dates and camera clocks without a time zone stay as recorded.

## v0.1.0-alpha.29 — 2026-12-28

[Release notes](docs/RELEASE-v0.1.0-alpha.29.md) · [Changes since alpha.28](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.28...v0.1.0-alpha.29)

- Panel 0.1.19 passed automated checks and a live Premiere 27.0.0 trial on a Mac with internal storage. Verify the next save and bin counts on the field laptop.

- Open a Library moment in Premiere without saving your timeline. A missed preview no longer holds up later edits.
- Keep syncing other clips if Premiere cannot import a recording. The Library names the file and lets you retry with **Update Premiere**. Switching projects clears the previous project’s status.

- Wait for OffShoot to finish applying settings before reporting a failure.
- Use the Mac’s Data volume for local shoots. Setup and the indexer recognize the same destination, including Finder paths in transfer receipts. The health check distinguishes an installed application from a configured, accessible ingest folder.
- Keep People suggestions available between assignments. Diagnostics include People request timings. Clip details show available recording or file dates separately from the ingest day.
- Update the Library and Premiere panel together. Existing paired projects automatically revisit People and Tag assignments independently of transcript reads. Check actual Search Bin matches after the save.
- No new weights, AI pass or manual retagging required. Leave existing destinations and CCC tasks unchanged. Preserve queued work and use a matching panel and Library for rollback. Field acceptance pending.

## v0.1.0-alpha.28 — 2026-12-28

[Release notes](docs/RELEASE-v0.1.0-alpha.28.md) · [Changes since alpha.27](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.27...v0.1.0-alpha.28)

Update the Library and existing panel to 0.1.16 together. Reopen the paired project with automatic sync on. Existing projects get a fresh sync without a media scan. Ingest and CCC settings stay unchanged. Keep the matching panel and Library together on rollback and preserve pending work.

- **Find clips in Premiere** — People and Tag Search Bins can include clips even when Premiere cannot update their notes, markers or transcripts. Field Lab leaves those edits in place.
- **Check the saved result** — Details shows how many expected matches appeared in Premiere. Export diagnostics includes the affected step and field without copying the text of your edits.

## v0.1.0-alpha.27 — 2026-12-28

[Release notes](docs/RELEASE-v0.1.0-alpha.27.md) · [Changes since alpha.26](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.26...v0.1.0-alpha.27)

Reload the Library and update the existing Premiere panel to 0.1.15. Keep the pairing and queued changes. No rescan, ingest destination or CCC changes. Rolling back the software leaves saved project edits intact.

- **Quieter Premiere updates** — The Library and Premiere panel show what synced and when it saved. Open **Details** for clips or bins left unchanged. The Library also keeps individual take retries there. A paused sync still shows what to do next.

## v0.1.0-alpha.26 — 2026-12-28

[Release notes](docs/RELEASE-v0.1.0-alpha.26.md) · [Changes since alpha.25](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.25...v0.1.0-alpha.26)

Reload the Library after updating. Keep the existing 0.1.14 panel, pairing, queue, ingest destination and CCC tasks. Verify the next save in the paired project. No automatic backfill. Rolling back the software leaves changes saved in Premiere intact.

- **Premiere sync recovery** — A timestamp outside a clip could stop the entire Library update, including People bins. On restart the Library automatically retries the paired project. It trims overlapping ranges to the clip and leaves out unusable markers or words in the Premiere copy. Library notes and analysis stay intact. Update Premiere now shows progress and the outcome separately from the last save. Export diagnostics includes up to 24 timing examples with clip filenames. No reindex or new pairing required.

- **Fewer duplicate People** — Field Lab uses several views in one clip to bring anonymous face groups together. Reviewed poses count as one person when matching. Two people in the same frame stay separate even when one has several saved poses. Existing observations can benefit at the next normal regrouping without rescanning video. Software rollback leaves saved group changes in place.

- **People** — Apple Vision and a second check at a different image size help find faces behind sunglasses and in profile. New footage uses the existing selected stills and identity profiles. The installer builds the offline helper on the Mac. Existing clips can use [face-only recovery](docs/FACE-TUNING.md) without rerunning transcripts or captions. No automatic reindex. Rolling back software leaves added observations in the Library.

## v0.1.0-alpha.25 — 2026-12-28

[Release notes](docs/RELEASE-v0.1.0-alpha.25.md) · [Changes since alpha.24](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.24...v0.1.0-alpha.25)

From alpha.24, reload the Library and update existing Premiere panels to 0.1.14. Verify a fresh save in the paired project. Keep queued work, ingest settings and CCC tasks. New tables store manual People links without a media rescan. Read intervening entries for older installs. Rolling back software leaves saved edits in place.

- **Spelling suggestions** — People and Tags offer recent choices, partial matches and likely spellings as you type. You can pick an existing entry or deliberately create a separate one.
- **Possible duplicates** — Review similar names under People or Tags, swap which name to keep, combine and undo. In Premiere the matching Search Bins follow the next saved sync.
- **Tags** — Adding a tag clears Untagged immediately. Saves continue across clip switches, recover interrupted requests and resume drafts when you reopen a clip.
- **People** — Link someone to a clip by name even if the camera never sees their face. Search includes those links. Removing one leaves detected faces and voices intact.
- **Premiere** — The updated panel creates a Search Bin for each named person under Field Lab → People, alongside Tags. Update the Library and the panel together. Names, merges and removals carry over on sync.

- Added installer checks after the alpha.24 checksum issue with panel 0.1.13. The original tagged guide listed the previous installer checksum. The published installer is unchanged. Release checks now compare the guide with the packaged panel.

## v0.1.0-alpha.24 — 2026-12-28

[Release notes](docs/RELEASE-v0.1.0-alpha.24.md) · [Changes since alpha.23](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.23...v0.1.0-alpha.24)

From alpha.23 or earlier, refresh the Library and update existing Premiere panels to 0.1.13. Keep the current project, pending edits, ingest destination and backup tasks. Read intervening entries for older installs. Verified on disposable libraries and Premiere 25.6.6 projects. The installed panel and first fresh save still need verification on each recipient Mac.

- **Library** — Find untagged footage across a shoot or within a card. Organize tags in groups and correct, merge or delete a tag across clips with Undo. Existing tags start ungrouped. Choose Organize to move several into a new or existing group at once. Tag changes leave media and note text alone.
- **People** — Opening a clip loads its people first. Details and suggested matches load on demand. Brief interruptions retry automatically. Diagnostics include timings for the separate requests.
- **Premiere** — Managed tag Search Bins follow Library groups and spelling changes. Update the panel alongside the Library and reopen Premiere before syncing. Verify a fresh save on the recipient Mac. Existing projects gain tag tables and indexes on first use. No media reindex or model download is required for these changes. An older build cannot manage groups. Rolling back the software does not undo tag edits.

- The [backup rotation guide](docs/BACKUP-ROTATION.md#short-requests-for-codex) gives Codex short requests for advance setup, switching disks and finishing an offline switch. It preserves the prepared date boundary across sessions. These are documentation and skill updates only. Offline backups use the prepared CCC task directly until the Desktop shortcut is rebound. No automatic switch, installation or change to existing tasks.

## v0.1.0-alpha.23 — 2026-12-25

[Release notes](docs/RELEASE-v0.1.0-alpha.23.md) · [Changes since alpha.22](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.22...v0.1.0-alpha.23)

From alpha.22 or earlier, update existing panels to 0.1.12 and reload the Library. Preserve pairing and pending work. Read intervening entries for earlier baselines. Tested on Premiere 25.6.6 and Chrome with disposable projects. Recipient installation and the next field save remain to be checked.

- New dedicated CCC tasks mirror included folders so deleted copies disappear from the active backup on its next run. Excluded folders stay protected. Existing tasks keep their settings unless the operator requests a change. This is a setup procedure change only. Confirm actual behavior with CCC Preview and a disposable restore test on the recipient Mac. Software rollback does not restore removed files.

- The Library header shows unique video time and time including duplicates, down to seconds. Removing extra copies reduces the inclusive total. Both use existing catalog data across the shoot, including known offline durations. Reload the Library after updating. No reindex, new models or schema changes are needed.

- Desktop Backup follows the current primary's CCC task after a drive switch. Refresh the managed Desktop apps as part of the update. An unfinished switch leaves the old and new tasks alone.
- The Library and AI Progress identify incomplete transfers even while another card is indexing. Available verified clips can proceed. Field Lab recognizes tracked moves and duplicate cleanup. Older transfers without file lists still rely on dedicated card folders.
- Undo identifies the most recent applicable notes and tags copy after you leave and return. Rapid tag changes survive switching clips and verification of a new copy.
- Premiere sync follows moved and renamed Field Lab clips after an interrupted import. Clips you removed stay out when their files come back. Previously discarded edit history cannot be reconstructed.
- People keeps naming and separation decisions across ingests. Combining another group leaves a disputed name open until you choose one.
- Chat distinguishes speakers, people seen on camera and people mentioned in dialogue. Search groups repeated copies before choosing the top results in the live and static Library.
- DJI 360 clips can use a matching camera preview from another copy on the same drive, including after cleanup. No OSV conversion or generated proxy. Late microphones contribute new speech to the combined transcript without repeating existing lines when timing is unchanged.
- Status, diagnosis, starting, stopping and reconciliation can use an active installation offline even if the download cache was cleared.

These changes reuse existing media and analysis. No new model downloads or shoot-wide reindex are required. Refresh existing static exports to pick up viewer changes. Rolling back the software does not undo saved editorial changes.

## v0.1.0-alpha.22 — 2026-12-24

[Release notes](docs/RELEASE-v0.1.0-alpha.22.md) · [Changes since alpha.21](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.21...v0.1.0-alpha.22)

- Local Chrome testing confirmed two selected copies removed and 108 unchecked copies preserved during simulated indexing. Field laptop verification remains pending. No new model downloads or schema changes. Rolling back cannot restore deleted copies.

- Delete selected duplicates while AI indexing continues. An unrelated card arriving during the check no longer cancels your selection. Field Lab still compares each selected copy byte for byte with its original.
- The Library shows elapsed time, the number of copies removed and their total size. If cleanup stops, it refreshes the list once, keeps remaining selections and explains what happened. **Export diagnostics** includes recent cleanup outcomes without filenames.
- Update the Library service and viewer together. Reload any open Library tabs to use the new selection controls. No reindex, Premiere update or changes to OffShoot or CCC are required.

## v0.1.0-alpha.21 — 2026-12-24

[Release notes](docs/RELEASE-v0.1.0-alpha.21.md) · [Changes since alpha.20](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.20...v0.1.0-alpha.21)

- Premiere panel 0.1.11 saved two revisions automatically in a local 789-clip recovery test. Confirm a fresh save after updating the field laptop.

- New footage saves in Premiere before notes, transcripts, tag bins and synced takes. One unavailable recording or a slow Search Bin can no longer hold up the rest of a card.
- Keep the bins and clips you moved or renamed, frame-level changes to markers and corrections to transcripts. Switching projects pauses delivery until you return. A pass that leaves every clip unchanged frees the queue for the next ingest.
- Recovered Premiere projects now check for Field Lab clips across the project. A changed project ID and a few moved or relinked clips no longer stop an otherwise recognizable shoot from syncing. Existing queued snapshots resume with automatic sync on.
- Save the clips that can sync, preserve editorial changes and list exceptions in Premiere and the Library. Recheck with **Update Premiere** after reconnecting media. Diagnostics include counts and anonymized examples.
- Update both the Library and existing panel together. Keep the pairing and queue. See [Premiere recovery](docs/PREMIERE-UPDATE.md).

## v0.1.0-alpha.20 — 2026-12-24

[Release notes](docs/RELEASE-v0.1.0-alpha.20.md) · [Changes since alpha.19](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.19...v0.1.0-alpha.20)

- Tests covered interruptions, reconnected drives and synced takes. Live Premiere reconnected two test clips after cleanup with the bridge disconnected. Verify panel 0.1.10 and a new save on the recipient laptop.

- Delete selected, verified copies even when Premiere is closed or sync is paused. The next sync uses the retained files for imports and reconnects existing Field Lab clips. The Library lists old and current paths for manual relinking.
- Update both the Library and the Premiere panel together. Older panels cannot apply the new relinking requests. Preserve existing pairings, media, edits and cleanup history. See [duplicate cleanup](docs/OPERATIONS.md) for offline clips and interrupted requests.

## v0.1.0-alpha.19 — 2026-12-23

[Release notes](docs/RELEASE-v0.1.0-alpha.19.md) · [Changes since alpha.18](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.18...v0.1.0-alpha.19)

Use [the normal update](docs/UPDATE.md) and update existing Premiere panels to 0.1.9. Preserve the project pairing, edits, pending snapshots, OffShoot and CCC. Reuse alpha.18 models and analysis. No reindex is required. Rolling back the software leaves saved Premiere edits in place.

- Premiere now refreshes clips missed by Search Bins on first import and verifies the resulting membership before saving.
- Premiere sync waits for projects to finish opening. After crash recovery, Field Lab can recognize its existing clips and resume a sync that stopped with the old project replacement warning. Partial matches may need confirmation in the panel. Duplicate cleanup still requires the saved project identifier.
- Shared diagnostics include the expected and observed Premiere identifiers, the number of matching clips and the recovery decision.

## v0.1.0-alpha.18 — 2026-12-22

[Release notes](docs/RELEASE-v0.1.0-alpha.18.md) · [Changes since alpha.17](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.17...v0.1.0-alpha.18)

Use [the normal update](docs/UPDATE.md) and update existing panels to 0.1.8. Preserve pairing, queued work, OffShoot and CCC. From alpha.17 reuse models, metadata and existing analysis with the same multi-primary capability. From earlier versions read intervening entries for model and data requirements, including automatic recovery of older empty transcripts. Apply only this release’s migrations. Software rollback leaves saved project edits and metadata in place.

Local checks covered interrupted cache refreshes, browser playback, and frame selection on real MOV and LRF footage. The 4K sample used less CPU but took longer to extract frames. Verify the new panel and a saved update on the recipient Mac.

- Offline Library refreshes skip unrelated database writes and reuse unchanged stills, catalog and search data. An older laptop cache can refresh once when its drive reconnects.
- The Library plays compatible stereo timecode recordings directly, routing the microphone to both speakers. Other recordings keep cleaned playback, with lower CPU use on supported Macs.
- AI groups frame requests and limits expensive comparisons on long recordings. Existing results stay available. New analyses can select different highlights on long takes. No extra model download, database migration or manual reindex is required.
- Library 360° playback uses the camera’s matching .LRF file exclusively. If it’s missing or unplayable, the viewer explains how to open the original in DJI Studio. New AI stills and transcripts use that LRF. Missing previews leave the original listed. Existing analysis is preserved. New Premiere syncs skip Osmo 360 recordings and no longer generate editing copies. Keep existing editing copies for earlier projects.
- Switching clips replaces the old viewer. Stalled previews offer a retry. Closing a timecode preview releases its conversion work.
- Alpha.18 was revised before field rollout. The original build at 73c1150 offered bulk cleanup only. The revised build adds checkboxes, Select all, Deselect all and live totals. Only checked copies go to Premiere for relinking and deletion. Refreshing the list preserves exclusions. Interrupted cleanup returns restored copies to the list. Reload any older Library tabs after updating.
- Duplicates shows both file sizes and lets you preview each location before deletion. The final byte comparison stays in place.
- The Premiere panel checks for queued work before querying the project, batches imports and records the last sync phase. Export diagnostics includes playback and panel activity when available. Live Adobe crash recovery still needs field validation.
- [Disk and processing costs](docs/FIELD-RESOURCES.md) describes stored media, analysis, caches and temporary work.

## v0.1.0-alpha.17 — 2026-12-19

[Release notes](docs/RELEASE-v0.1.0-alpha.17.md) · [Changes since alpha.16](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.16...v0.1.0-alpha.17)

- Camera audio timecode now uses libltc. On first installation or update, Codex installs the small Homebrew dependency when available. The built-in decoder remains available offline if installation or loading fails. Readiness and diagnostic reports identify the active decoder.
- On startup, verified MOV, MP4 and WAV recordings with older empty transcripts get a deeper scan and a fresh analysis. Newly silent results are reusable. Switching from fallback to libltc automatically revisits the affected scans. Existing speech and compatible results remain reusable. No new models, manual database conversion or library reset are needed.
- From alpha.16 or earlier, read intervening entries and follow the [normal update](docs/UPDATE.md) and [timecode instructions](docs/OPERATIONS.md#camera-timecode-and-separate-microphones). Earlier builds lack the new retry marker. Rolling back software leaves saved results in place. Local checks used one camera MOV and four DJI WAVs, with installation on a field machine still pending.

## v0.1.0-alpha.16 — 2026-12-19

[Release notes](docs/RELEASE-v0.1.0-alpha.16.md) · [Operator guide](docs/OPERATIONS.md) · [Changes since alpha.15](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.15...v0.1.0-alpha.16)

- The Library shows total video time across the shoot, counting confirmed duplicates once. People saves recover from lost replies. Duplicate cleanup explains what is waiting and resumes availability after Premiere saves.
- Camera and recorder matching covers additional timecode formats, split files, midnight and separate ingest drives. Consistent waveform measurements refine timing automatically. Hear a mic while following the picture, adjust or unlink it and search the combined transcript. Clean previews and speech analysis keep useful audio channels.
- Premiere links WAVs in place. A synced sequence plays all microphones and camera sound, silencing only clearly isolated timecode. Later mics follow supported cuts on new tracks. Changed timing or ambiguous cuts produce a separate sequence. Retry or restore one take without blocking other imports.
- Osmo 360 gains motion smoothing in the viewer, six viewing directions for analysis and automatic panoramic editing copies for paired Premiere projects. Allow about 1.5 GB per hour for these copies. Use DJI Studio for the final calibrated stitch.
- Diagnostics retain short summaries of previous sessions. Temporary database access failures retry without discarding queued work.

**Update and recovery.** From alpha.15, update the service, viewer and Premiere panel 0.1.7 together and reopen Premiere. From older installations, also follow the intervening entries below. Keep both drives connected for linked recordings. Background checks reuse existing results and revisit affected audio, missing transcripts and Osmo analysis. No additional model download or manual database conversion is required. Existing saves and original media stay in place. Keep the new software for revised audio choices and take history. Older builds cannot interpret all of them. Follow the deployment rollback guard and preserve current project data.

**Validation.** Local Premiere saved and reopened a real camera take, four DJI recordings and a 360 editing copy. A separate live test added two mics to a trimmed cut. Cross-drive paths used two local folders. Physical drive disconnects and the installed field package still need field acceptance.

## v0.1.0-alpha.15 — 2026-12-19

[Release notes](docs/RELEASE-v0.1.0-alpha.15.md) · [Changes since alpha.14](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.14...v0.1.0-alpha.15)

- Premiere builds editable sequences in **Field Lab → Synced Takes** with a separate track for each matching WAV. An isolated timecode channel is disabled. Combined stereo camera audio stays enabled for editing. Each sequence is handed over to the editor after Premiere confirms the save. Later microphone arrivals create a new version.
- The Library links MOV and MP4 takes with overlapping same-day Broadcast WAV recordings across card folders. Jump between recordings at the matching moment and filter the combined transcript by microphone.
- Camera previews and speech analysis exclude detected audio timecode. Existing ingests receive background clock checks and affected videos queue for fresh analysis. Static exports include clean previews. Camera originals stay intact.
- Diagnostics include counts of detected clocks, linked recordings and transcript coverage.

From alpha.14, update existing panels to 0.1.6 and restart Premiere. Older installations should read intervening entries and follow only the selected update procedures. Keep the pairing, current ingest primary, CCC tasks and Backup binding. No new models or data capability change. Existing clocks and delivery records use additive inventory and bridge metadata. Compatible analysis is reused. Allow space for new analysis on affected clips and listening copies on static export. Software rollback cannot undo saved sequences or restore a previous metadata state.

Local tests covered real microphone recordings, browser playback, restart and edit preservation, adapter replay, and Premiere 26.2.2 save and reopen using the development adapter. Verify the CCX installation, actual recordings and a new saved revision on the recipient Mac.

## v0.1.0-alpha.14 — 2026-12-19

[Release notes](docs/RELEASE-v0.1.0-alpha.14.md) · [Changes since alpha.13](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.13...v0.1.0-alpha.14)

- Export diagnostics records recent edit results, background work, duplicate counts, database failures and Premiere sync progress without collecting names, paths or raw error text. People shows save progress and distinguishes a delayed refresh from an unconfirmed save.
- Indexing retries temporary database access failures. A temporary SQLite error preserves the queue and search cache. The Premiere panel creates bins and move actions while holding the project lock. Install the updated panel before retrying a blocked first sync. The [panel update procedure](docs/PREMIERE-UPDATE.md) covers the attached 0.1.5 CCX and runtime verification.

- Duplicates lists every file covered by the delete button alongside its original. The count and size apply to the visible rows.

- The local Library discovers DJI Osmo 360 .OSV recordings in existing verified transfers on startup. Keep companion .LRF files alongside originals for faster interactive viewing. The bundled viewer includes hls.js for playback from the original when needed. AI samples both lenses. Ordinary analysis results remain reusable. No new models, full-size proxy exports or Premiere panel changes are required for this feature. Raw OSVs stay out of automatic Premiere imports. [Viewing instructions](docs/OPERATIONS.md#dji-osmo-360)

- Corrects the cleanup restriction in alpha.13. A paired project now requires an open, updated Field Lab panel with automatic sync on for permanent cleanup. Premiere checks every affected path, saves new links and verifies the surviving media. Manually imported references and proxies block removal. Other projects cannot be checked. [Field instructions](docs/OPERATIONS.md#free-space-on-the-ingest-drive).
- Notes and tags follow verified content across locations on the same primary. The Library can recover browser drafts from retired paths. Copy waits for the current tag save. Undo in People tolerates unrelated changes during indexing.
- The bridge repairs missed exchange writes, indexes prior sources and retains native clip identities for later metadata sync. Both ends accept up to 10,000 assets and the service accepts receipts up to 128 MiB. These are input limits, not a performance guarantee.
- From alpha.13 or earlier, deploy the matching Premiere panel and service together. Preserve pairings, databases, media and queues. Older installations should also follow the intervening update notes. No model downloads or AI reindex are needed. New SQLite tables and indexes use local space and backfill source paths on first access. Software rollback cannot reverse saved Premiere links or permanent removals. Older panels cannot maintain redirected clips.
- Local validation includes a synthetic two-file Premiere 26.2.2 edit using the native adapter through a developer panel, a save and reopen check, browser stress and simulated interruption tests. Packaged installation and the recipient's hardware and project still need acceptance.

## v0.1.0-alpha.13 — 2026-12-14

[Release notes](docs/RELEASE-v0.1.0-alpha.13.md) · [Changes since alpha.12](https://github.com/mattb/field-lab-deployed/compare/v0.1.0-alpha.12...v0.1.0-alpha.13)

- The Library shows one clip per verified content identity on each primary. Expand the locations below a title to see each path. Grouping has no effect on disk contents or existing Premiere references.
- Notes autosave on typing and navigation with local draft recovery, automatic retries and editable time ranges. Selecting a suggested name in People combines the groups with that existing person and supports undo.
- Browsing, editing and Premiere now read live inventory independently of AI startup. Failed model startup leaves work queued for retry. Premiere queues available clips first and follows up with AI metadata automatically. No new models, reindex or pairing steps are required.

- Verified OffShoot folders appear in the Library before full media reads or model inference. Field Lab probes durations independently, reports backlog and per-file hash progress, and reuses unchanged identities. Premiere can process clips as durations arrive.
- Playback releases previous streams. Catalog polling skips unchanged responses. Notes load per clip, and early edits follow the clip through content identification. A retried note save can recover a committed response.
- Added People multi-select, timed note controls, batch copying of saved notes and tags with guarded undo, one-click permanent removal of verified duplicates with a fresh byte comparison against the earliest ingest, and a local diagnostic download. See [field operations](docs/OPERATIONS.md#working-while-ai-catches-up).
- **Adoption** preserves original media, existing project and queue locations, model selection, OffShoot settings, Premiere pairing and CCC tasks. New SQLite tables track early edits, receipts and batch history. Preserve the current database, queue and cleanup journal. Older builds cannot reconcile provisional edits or interrupted moves. Finish recovery before considering rollback. Only the explicit **Delete … permanently** action removes media.
- **Evidence** includes disposable previous-release upgrade checks, browser playback with generated short clips, interrupted database writes and rename recovery. A production laptop, its full media load and a live Premiere save still require field verification.

## v0.1.0-alpha.12 — 2026-12-03

- Routine ingest and indexing use the configured mounted volume name and check that the shoot folder is on that mount. The AI Indexer gives a next step when the drive or shoot folder is unavailable and retries automatically. Existing queue IDs and explicit setup, cutover and CCC checks retain their current format and behavior.

- **Adoption/update impact:** Keep the configured ingest volume name, queue, models, and CCC setup. The manifest retains the preservation procedure. No new weights, data migration, or reindex are required from alpha.11. See [alpha.12 notes](docs/RELEASE-v0.1.0-alpha.12.md).

## v0.1.0-alpha.11 — 2026-11-15

- Adds explicit recoverable cutover between UUID-owned ingest primaries, separate CCC task sets/date-assignment ledgers per primary, retained old-drive pairs, and the [cutover skill/procedure](docs/MULTI-PRIMARY.md). Desktop Backup follows the accepted active primary; selecting or backing up an older primary does not repoint it.
- Adds a shoot-wide library using the existing Orama semantic/CLIP architecture and namespaced ownership. Laptop caches hold metadata, vectors and stills so offline volumes remain searchable/readable. Source edits/playback require the owning drive; People evidence is not automatically merged across volumes. Chat and Premiere operations are scoped to a connected primary.
- Adds pending-intent guards, explicit validation startup, stopped-service acceptance/final commit, atomic cache publication and unknown-CCC-attempt reconciliation. CCC alone copies originals; task/filter configuration and endpoint evidence still require author-supported UI. Human acceptance records are attestations, not independent proof of copy/restore checks.
- **Adoption/update impact:** the usual repository-URL update uses `multi-primary-preserve-v1`, capturing/checking current ingest configuration, Backup binding, registry if present and read-only CCC inventory without changing them. It does not initialize a primary, cut over, rebind Backup or edit/create CCC tasks, including when an older migration receipt is absent/pending. Existing single-primary installs remain single-primary until an explicit cutover request; existing registries/pending intents remain intact. Read old changelogs as history, not cumulative permission to replay superseded CCC migrations. See [alpha.11 notes](docs/RELEASE-v0.1.0-alpha.11.md) and [preservation procedure](docs/MULTI-PRIMARY-ADOPTION.md). Preserve shared state, old tasks, copies and metadata. Capability `multi_primary: 1` blocks unsupported older writers. No new model weights or blanket reindex required; compatible vectors/results are reused, with added laptop cache storage. Code rollback does not reverse registry/external app changes or subsequent edits.
- **Validation/limits:** [development validation](docs/TESTING-MULTI-PRIMARY.md) uses disposable roots and injected volume/app identities, including failure/replay/reconnect cases; viewer tests/build cover namespace collisions, offline guards and shared search. Real recipient OffShoot destination/verified ingest, CCC filter/copy verification and restore acceptance remain required. See the GitHub release for final exact-commit CI results; these checks do not certify the recipient field laptop.

## v0.1.0-alpha.10 — 2026-11-15

Changes since alpha.9: one repository-URL request now resolves the newest published release, including prereleases, pins its tag/commit and follows the selected release's own update manifest. Normal updates include declared workflow migrations; explicitly software-only updates remain narrower. README, AGENTS and the main skill all route to [the same entry point](docs/UPDATE.md).

- Adds `FIELD-LAB-RELEASE.json`, published-release discovery and validation of the selected manifest/procedure paths. No stable-only `/releases/latest` fallback or guessed moving-branch release.
- Requires per-release change/upgrade notes and developer maintenance rules. Includes this history so an older laptop can understand cumulative changes without this chat or a large pasted prompt.
- Includes `ccc-date-filter-v1` as an idempotent workflow migration: retain correct existing setup; reconcile pending handovers; configure only dedicated Field Lab tasks on established/operator-selected disks; bind Backup after acceptance. Missing destination/app-control or verification evidence remains pending.
- **Update impact:** no model pins, dependency lock, analysis recipe or project data schema change relative to alpha.9; no reindex needed for these changes. Preserve all shared state and migration history. The update procedure may perform scoped CCC setup after software activation; a software-only request does not.
- **Validation/limits:** release-selection/manifest tests, source candidate tests, existing deployment suites and independent short-request roleplay. This is not proof of CCC UI/physical copy acceptance on the recipient laptop.
- Source: [one-prompt entry implementation](https://github.com/mattb/field-lab-deployed/commit/8d238e64b8f18a1163a7e1f105c19174bb52f163), plus the changelog/maintenance follow-up included in this tag. [Release notes](docs/RELEASE-v0.1.0-alpha.10.md).

## v0.1.0-alpha.9 — 2026-11-15

Changes since alpha.8: replaces the former backup rotation implementation with CCC reading original dated project folders directly. Removes the former rotation engine/UI/CLI and their tests; existing copies, tasks and private records are preserved.

- Adds the backup skill and read-only date-filter proposal helper. Previous tasks Include assigned dates; current Excludes all previous assignments. CCC UI remains necessary for task/filter changes; no headless import API is claimed.
- Adds the native Desktop **Backup** action, installed with the four core apps. It has no predefined task; a private atomic binding identifies current. Refreshes preserve the binding; launch checks task existence/CCC idle and starts via the published CLI. It does not stop metadata writers or independently verify a copy.
- Adds first-set/adoption instructions, legacy-task/preflight/schedule inspection, assignment and pending-handover records, candidate/source packaging tests and blinded local-folder roleplays.
- **Update impact:** no new models, dependency lock, inference recipe or project schema relative to alpha.8. No backup-driven reindex. At this historical release, software update and backup adoption were separate requests; alpha.10 removes that extra-prompt requirement. Retired automation must be inspected rather than restarted. Code rollback does not undo CCC configuration.
- **Validation/limits:** 505 local Python tests (five skips), 45 viewer tests/build and all four CI jobs passed. A clean source archive compiled an unbound native shortcut in a disposable folder. Actual laptop activation, CCC UI filters and physical copy/restore remained recipient checks.
- Source/tag target: [726fb56](https://github.com/mattb/field-lab-deployed/commit/726fb5685b34d696e94778272db3b371c84c01ee). [Release notes](docs/RELEASE-v0.1.0-alpha.9.md).

## v0.1.0-alpha.8 — 2026-11-14

Changes since alpha.6 (there was no published alpha.7): Premiere bridge and sealed plugin package/install/update tooling; production transcript adapter, exact-tag Search Bins, source metadata/markers, previews and selects. Editor-owned changes surface conflicts instead of silent replacement.

- Adds separate asset tags/autocomplete, resizable folder navigation and one global semantic/CLIP search using the existing Orama architecture.
- Adds additive unified People, face/voice review and cross-recording evidence, with visible/heard distinctions and preserved legacy records. Adds AV validation and private editorial-plan helpers.
- Adds read-only static export and browser-compatible prebuilt search vectors; optional private S3/CloudFront publishing is a separately requested operation, not installation behavior.
- Included an optional backup rotation implementation inherited from the withdrawn draft; that implementation is retired/removed by alpha.9. Preserve any existing backups and records; do not run its removed commands after updating.
- **Update impact:** new durable tag/Premiere/People metadata. People migration creates a SQLite backup/receipt and verifies legacy evidence preservation; `unified_people: 1` capability checks block older incompatible writers. Code rollback does not reverse data migrations or native Premiere changes. No model-lock/requirements/ingest-engine change relative to alpha.6; these additions are not a blanket request to rerun ASR/VLM. Inspect the actual reindex plan, and perform explicit migration/maintenance where needed.
- **Validation/limits:** automated contracts and failure tests plus actual Premiere 26.2.2 trials on one development Mac and private static delivery checks. No fresh field-laptop or physical CCC certification. Full-suite publication evidence is in the GitHub release; later current-source validation counts must not be attributed backward.
- Source: [dac937d](https://github.com/mattb/field-lab-deployed/commit/dac937d), [64f8514](https://github.com/mattb/field-lab-deployed/commit/64f8514adcd77c3bc39258d8a2d27661cf155fd0) (tag target; child-process contract fixture portability). [Detailed notes](docs/RELEASE-v0.1.0-alpha.8.md).

## v0.1.0-alpha.7 — withdrawn draft, not a published release

The initial backup rotation work was committed in [066f8ae](https://github.com/mattb/field-lab-deployed/commit/066f8ae). [ece0323](https://github.com/mattb/field-lab-deployed/commit/ece0323) marked it unreleased and restored the alpha.6 install pin. There is no surviving alpha.7 remote tag or published release in the audited inventory. Its code subsequently shipped within alpha.8 and was removed in alpha.9. Do not infer a field installation or acceptance from the draft's tests. Preserve existing user data and task configuration.

## v0.1.0-alpha.6 — 2026-11-07

Changes since alpha.5: documentation for optional MTP camera → MacDroid → OffShoot folder-source ingestion, with companion-file preservation, destination identity checks, receipt gating and adapter-cache verification limits.

- **Update impact:** documentation-only; no application code, model lock, analysis profile, project schema, hooks or CCC/OffShoot setting change. No reindex. MacDroid is optional and separately installed/licensed; never install/change it merely as a software update.
- **Validation/limits:** development observation established folder acceptance/enumeration, not a full verified camera transfer. Physical transfer/interruption tests and device-specific compatibility remain required.
- Source/tag target: [9be61c4](https://github.com/mattb/field-lab-deployed/commit/9be61c4198bc8c75afbde5ae1533a0ab2fc41bd8). [Detailed notes](docs/RELEASE-v0.1.0-alpha.6.md).

## v0.1.0-alpha.5 — 2026-11-07

Changes since alpha.4: conservative automatic face grouping policy, face-only backfill/regroup maintenance on saved stills and preservation of operator matching feedback/identity constraints. Deployment exposes planning and explicit application rather than clearing the project.

- **Update impact:** do not reset People/face evidence or rerun all audio/captions for a requested face-only repair. Follow [face maintenance](docs/FACE-TUNING.md), review the actual plan and retain backups/legacy IDs. No weights or SQLite schema changed, but detector implementation changes conservatively affect the whole-analysis profile. Face-only maintenance is an explicit alternative on existing saved stills; normal installation does not silently run it. Model/readiness and real recognition quality are separate checks.
- Source: [b61b168](https://github.com/mattb/field-lab-deployed/commit/b61b168), [bdd56e8](https://github.com/mattb/field-lab-deployed/commit/bdd56e846797af0d4f0f571219b5d54aebe948ef) (tag target; portable policy fixtures retain the production SQLite gate).

## v0.1.0-alpha.4 — 2026-11-06

Changes since alpha.3: preserve per-file analysis failure causes through retries/reconciliation, bound scratch cleanup races without hiding the original error, and explicitly apply operator-confirmed clip face labels atomically. Portable release source identity excludes Git worktree control files.

- **Update impact:** retain old analysis objects and operator metadata; no project schema migration was claimed. The changed analysis implementation creates a new analysis profile despite unchanged weights/prompts; inspect the registered-scope reindex plan before restarting work. Never clear an index or restore old operator state as an update workaround.
- Source: [5edce72](https://github.com/mattb/field-lab-deployed/commit/5edce72), [e605241](https://github.com/mattb/field-lab-deployed/commit/e605241), [9ebf67d](https://github.com/mattb/field-lab-deployed/commit/9ebf67d653cf5fd0359cf622901b8365453f13a4) (tag target). [Recovery upgrade guidance](docs/UPGRADES.md#recovery-hardening-in-alpha4).

## v0.1.0-alpha.3 — 2026-11-06

Changes since alpha.2: retry/reconcile transient project publication contention rather than dropping ingest work; keep the service/status useful while another process holds the project lock. Prolonged lock contention returns work to pending; other failures remain visible.

- **Update impact:** retain queue, completed analysis and operator data. Resume/reconcile pending work; do not reset jobs or kill unrelated holders to bypass locking. No model/analysis recipe or project schema changed; no reindex was required for alpha.3.
- Source/tag target: [7d122fa](https://github.com/mattb/field-lab-deployed/commit/7d122fa8e6729db1793e3ee8cb9abf75a1ff296a).

## v0.1.0-alpha.2 — 2026-11-06

Changes since alpha.1: split fast ingest and large local agentic-chat model roles. Qwen3.5-4B remains the ingest VLM; Qwen3.8-27B is the chat/tool/image-inspection role. Adds pinned 27B assets, separate readiness/identity checks and owned-server lifecycle behavior. Reindex planning can run read-only while the service is active; execution still requires a clean stop.

- **Update impact:** new large model download/storage and recipient memory/performance acceptance; weights stay outside Git. Chat-role changes are excluded from ingest invalidation; model/dependency/analysis changes from any older baseline still need the actual reindex plan. Preserve shared model generations and existing metadata. Do not terminate an operator-owned unrelated model server.
- Source/tag target: [6b3e837](https://github.com/mattb/field-lab-deployed/commit/6b3e83786f7dcf2caed94f2a1490a7a93162cb0a). [Model roles](docs/MODELS.md).

## v0.1.0-alpha.1 — 2026-11-05

Initial published deployment: local media indexing/search/chat and persistent operator metadata, pinned offline assets, OffShoot verified-ingest receipt gate, durable queue/reconciliation, isolated source releases and candidate checks, machine-specific configuration and Codex install/update skill.

Before the first tag, follow-up commits added OffShoot readback and complete-card settings checks, bounded shutdown/profile handling and upgrade playtests, portable Swift source inclusion, native Desktop actions, clean install paths with spaces, APFS volume identity resolution and the pinned install prompt.

- **Update impact:** first setup downloads dependencies/models and requires selected physical destination, offline readiness, disposable own-media checks and actual OffShoot acceptance. No developer datasets/configuration ship. Original media, shared state and project metadata are distinct from executable releases; rollback is code selection, not restoration of old operator data. CCC setup is separate in this historical release.
- Source: initial [6362d11](https://github.com/mattb/field-lab-deployed/commit/6362d11), then eddfbc8, 9149f47, befee92, 0649b32, 526104b, through tag target [c6f4891](https://github.com/mattb/field-lab-deployed/commit/c6f4891623175be046f40ae2182d871f59748f27).
