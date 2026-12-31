# Install and maintain Field Lab

Field Lab runs locally on an Apple Silicon Mac. OffShoot Pro copies and verifies complete cards; Field Lab queues and indexes only verified ingests; CCC can later copy the media and `_DIT_NOTES` to a second drive. This repository includes no footage, face/voice labels, project database or prebuilt dataset. Use your own media for smoke tests.

First installation needs internet and at least 65 GB free for model downloads, installed generations, caches and build tools. [Model roles](MODELS.md) keep Qwen3.5-4B on the ingest path and load Qwen3.8-27B for agentic chat. The currently supported deployment target is Apple Silicon with macOS 27 or later, plus Xcode Command Line Tools (including Swift). Install and activate OffShoot Pro 26.3 or later separately. Install CCC separately if it will be used. The installer does not purchase apps or licenses. Older Macs/macOS versions have not been validated by this deployment.

Use the copy/paste [first-install prompt](prompts/FIRST-INSTALL.md) or [field-update prompt](prompts/FIELD-UPDATE.md) in Codex. They ask Codex to inspect the actual machine and run the checked-in scripts rather than infer settings from a development machine.

## Commands used by the prompts

Run these from the reviewed source checkout. All paths containing spaces must stay quoted. Installation and update preparation use a checksum-pinned Python. Once installed, `start`, `stop`, `status`, `doctor` and `reconcile` use the active release’s Python, even offline with an empty download cache.

```sh
bash deploy/bootstrap.sh status
bash deploy/bootstrap.sh install
```

`install` prepares and checks a candidate; it prints a `release_id` and does not activate automatically. At a quiet point, substitute that exact ID and the operator-selected destination:

```sh
bash deploy/bootstrap.sh activate --release RELEASE_ID --offshoot-idle
bash deploy/bootstrap.sh configure --volume "/Volumes/YOUR DRIVE" --ingest-folder Ingests
bash deploy/bootstrap.sh configure-offshoot --offshoot-idle
bash deploy/bootstrap.sh verify-offshoot
bash deploy/bootstrap.sh desktop
bash deploy/bootstrap.sh doctor
bash deploy/bootstrap.sh start
```

`--offshoot-idle` records a check you have actually made in OffShoot; it does not detect running transfers. Do not supply it while copying or merely because a timeout expired. Configuration backs up affected OffShoot settings and changes its destinations. Review the planned destination first. `verify-offshoot` reads back preferences, active preset and hook files; selected disk dropzones still need visible confirmation and a disposable verified transfer. Service startup is separate so settings can be reviewed before processing.

For updates, fetch/check out the maintainer's stated tag or commit in the source checkout, preserving local changes, then:

```sh
bash deploy/bootstrap.sh update
bash deploy/bootstrap.sh activate --release RELEASE_ID --offshoot-idle
bash deploy/bootstrap.sh desktop
bash deploy/bootstrap.sh doctor
bash deploy/bootstrap.sh start
```

The candidate ID is a source-tree hash, distinct from the Git commit; record both. `--home "/chosen/application/home"` selects another application home on every command. Use the same home consistently. `stop`, `reconcile`, and `status` are available through the same entry point. Roll back at a quiet point with `rollback --offshoot-idle`, check `doctor`, then explicitly `start`; review database compatibility first. No command here configures CCC. `ccc-status` inventories its supported CLI without changing tasks; see [CCC setup](CCC-SETUP.md). Read [analysis/UI upgrade behavior](UPGRADES.md) before requesting a reindex.

The optional [Desktop apps](DESKTOP.md) provide double-click entry points for ingest, library, native progress, stopping AI and starting the current CCC backup task. They keep their paths across release switches.

For Image Capture/MTP devices without a mounted filesystem, see [MacDroid ingestion](MACDROID-INGEST.md). The adapter supplies an optional folder source to OffShoot; the verified physical destination, receipt gate, AI service and separately configured CCC remain the same. Native CloudStorage caching limits claims about independent camera rereading. This is not an automatic camera importer or a substitute for the adapter's physical acceptance test.

## Premiere plugin

For the separately requested native Premiere bridge, follow [install/update packaging](PREMIERE-INSTALL.md). `bash deploy/bootstrap.sh premiere ...` stages sealed runtime candidates, accepts Adobe-produced CCX installers, invokes Adobe UPIA while Premiere is closed, and reconciles interrupted outcomes. Installed Adobe registration and fresh native workflow verification are separate gates. This does not change OffShoot or CCC settings. Plugin state/artifacts live under application `shared/premiere/`; project journals remain beside media.

## What persists

The source checkout can be anywhere outside a media project. The installed application uses this layout by default:

```text
~/Library/Application Support/Field Lab/
  current -> releases/<release-id>
  previous -> releases/<previous-release-id>
  releases/<release-id>/       # isolated code, tools, virtualenv and built UI
  shared/
    config.json               # this machine's drive UUID, paths, port and switches
    model-generations/<lock-hash>/  # pinned local weights; reused for the same lock
    runtime/                  # durable queue, receipts, state and diagnostics
```

Release publication changes a small pointer after preparation succeeds. Each release links to its model generation; a changed asset lock prepares a separate generation. Downloaded models and saved work are not removed when a release changes. Keep the source checkout and application home out of media ingestion scopes.

A media project's layout is independent:

```text
chosen-drive/Ingests/
  YYYYMMDD/CARD-COUNTER/       # complete OffShoot card copy, untouched by AI
  _DIT_NOTES/                 # AI objects, catalog, index and project.sqlite3
```

The durable project database contains operator names, notes, identity review, links and chat. Preserve `_DIT_NOTES` with the media. Back up application `shared/` separately so transfer evidence and pending jobs survive a laptop replacement. Neither location belongs in GitHub.

## Preparation and activation

Download/build a candidate while the existing application remains usable. Model preparation may use the network; ordinary ingest/index/search/chat must use local assets. An interrupted or incomplete preparation is not an installed release. Re-run the same preparation to reuse valid cached downloads.

Before activation, finish or pause work at a quiet point. No OffShoot transfer may be in progress. Stop the AI service through the provided command, not by force-killing arbitrary processes. The command requests termination, waits up to eight seconds, then may kill its own remaining process group; completed seals and committed metadata survive, and unfinished clips reconcile on restart. It does not promise that every inference finishes gracefully. A code switch does not authorize changing OffShoot preferences, resetting its counter, discarding jobs or touching project metadata.

After activation, verify the actual service, UI, offline assets and existing operator data. Keep the previous working release. If the mounted ingest drive is absent, preparation may complete but live ingestion validation cannot. Do not create a fake directory with the expected drive name.

## OffShoot configuration

Configuration is a first-install or explicit integration action, not part of every update.

1. Inspect connected writable volumes. Show the chosen mount, hardware/volume identity and planned ingest folder. Record the actual volume UUID; do not reuse an example UUID or trust the name alone.
2. Back up the user's current OffShoot preferences and any existing preset being replaced. Check there are no transfers running and open OffShoot's Disks view, closing settings/dialogs so its supported URL API can respond.
3. Install the complete-card preset with source-and-destination verification, no source-file renaming, no flattening, no move, no automatic ejection and transfer logging enabled. Preserve or advance the existing counter; never reduce it merely because the new ingest directory is empty.
4. Point scripts at the stable installed application path. Successful verified-transfer receipts authorize queuing; a callback by itself does not establish complete verification. Failed, partial and unsupported receipts must not trigger AI.
5. Run the [smoke test](SMOKE-TEST.md), including a small real verified OffShoot transfer, before depending on the automation.

Card names are labels, not reliable camera identity. Give each camera/card a clear name before the shoot when useful; keep the entire copied card hierarchy. Do not infer a camera model or person identity from a volume name.

## CCC

The software deployment commands do not themselves configure CCC. A normal agent-led update then applies the selected release manifest’s CCC workflow migration through [recipient adoption](BACKUP-ADOPTION.md); an explicitly software-only update leaves CCC unchanged. Establish the actual second physical destination before configuration. Configure one task from the actual ingest project to drive 2, including `_DIT_NOTES`; review what happens to deletions and reorganized folders before the first run. Do not enable a task that starts while OffShoot is copying or while Field Lab is writing the project. Stop AI cleanly before making a file-level clone of its metadata database; a live SQLite backup requires an application-aware snapshot/backup method.

Verify the second copy and check playable media before authorizing card reuse. A future Finder reorganization of drive 1 requires reconciliation and another CCC run; it is not propagated by OffShoot itself.

If the primary exceeds the size of each secondary drive, use the manifest-required or explicitly requested [date-filter rotation plan](BACKUP-ROTATION.md). CCC copies originals through dedicated per-disk tasks. Previous tasks include explicit assigned date/card folders; the current task excludes all prior assignments. Preserve private assignments and verification records across updates. The [backup skill](../.agents/skills/field-lab-backup/SKILL.md) guides the supported UI handover; there is no established headless filter configuration API. Do not claim a Desktop action can apply that configuration automatically or change unrelated tasks. A normal update may configure dedicated Field Lab tasks as required by its manifest after the actual endpoints are established.

## Working while AI catches up

Double-click **Field Lab Library** on the Desktop. Open **Files** and select the card folder. Once Field Lab has accepted the verified transfer and listed its media, you can play browser-compatible originals, tag them and add whole-clip notes. A clip marked **AI pending** can still be reviewed. Transcripts, sampled stills, People and semantic results fill in as analysis and search finish. The Library refreshes automatically.

Double-click **Field Lab AI Progress** to check the current step. Folder discovery, unfinished ingests and analysed clips count different things. Transfer verification stays with OffShoot. Field Lab computes a content identifier in the background for each new file so identical footage shares analysis and saved metadata. The time shown for a hash covers that file only. An unchanged file with a saved identifier normally skips this read.

Premiere can import clips once their durations are available. Field Lab saves new footage first so you can start cutting while it adds details. If you switch projects, sync resumes when you return. You can rename clips and move bins. Field Lab leaves your edits in place. The first update can contain just the footage and your notes. Later updates add transcripts and AI markers as they become available. If AI pauses, you can keep watching footage and writing notes. Leave the paired Field Lab panel open with automatic sync enabled. If Premiere was closed, let it save the pending revision and catch up with subsequent changes. Check the saved revision and clip count. Open **Details** for any clips left unchanged. If you edited them yourself, carry on. To try again after reconnecting footage, open **Field Lab Library** on the Desktop, click the Premiere status at the top right and choose **Update Premiere**.

If Premiere skips a file, the Library shows its name. Other clips keep updating. Once Premiere can open that file, choose **Update Premiere** to retry it. **Open preview in Premiere** moves the Source Monitor to the selected moment and leaves your timeline alone on Premiere 2027.

### DJI Osmo 360

Open **Field Lab Library** on the Desktop, expand **Files** and choose the date and Osmo card. Each .OSV recording appears once. Keep the matching .LRF beside it for playback, AI highlights and transcripts. Drag the picture or use the arrow keys to look around, use + and − to zoom and choose **Reset view** to return to the starting direction. Notes use the recording time.

Turn on **Smooth motion** to reduce small horizontal and vertical jolts during playback. It estimates movement from both lenses on the laptop. Turn it off if nearby movement makes the view drift. No extra video is saved. Field Lab reads the camera LRF for sound and six-direction highlights. It keeps earlier completed results and uses the OSV for file identity and duplicate checks. A recording missing its LRF remains in the Library. Restore its matching LRF alongside it and restart Field Lab for analysis.

The preview joins the two lenses approximately. If the LRF is missing or cannot play, open the original in DJI Studio. Osmo 360 recordings stay in the Library. Field Lab skips them during Premiere sync. Keep any existing files in `_DIT_NOTES/osmo-proxies` with the project so earlier edits can still find them.

On startup Field Lab checks previous verified transfers again. If a card is still missing, check the transfer in OffShoot and export diagnostics from the Library before copying it again.

The time beside the Library title totals video across the entire shoot, including cached durations from disconnected drives. It counts verified duplicates once and shows how many files still need a duration.

### When Finder shows more copies than the Library

In the Library, choose the day under **Files**. At the top right, choose **Check duplicates on disk** beside **Export diagnostics**. Check the drive and day, then choose **Check folder**. The check compares the cards inside that folder, including camera previews and files missing from the Library. It runs offline. Keep browsing or choose **Stop check** at any time.

Expand a result to see examples. A leftover preview is separate from the original movie. Two movies can also have the same video and sound but different timing or camera information. Keep those files. The check never deletes or relinks anything.

Choose **Save diagnostics with results** to download the report. Select **Include example file paths in the report** if you want support to see the folder and clip names. The ordinary **Export diagnostics** button still downloads a quick report without a disk check.

### Camera timecode and separate microphones

Field Lab uses libltc to read timecode from camera audio. During setup or update, Codex can run `brew install libltc` before the candidate build. If unavailable, the built-in decoder keeps working offline. **Export diagnostics** reports the active decoder. When a later build has libltc, it revisits earlier fallback scans.

On startup the indexer checks previously verified MOV, MP4 and WAV recordings. Older empty speech results get a deeper scan and a fresh analysis. If a clip is still silent, that result is reused on later starts. Leave the drive connected while it works.

Ingest camera and mic cards with OffShoot in any order. Double-click **Field Lab Library** on the Desktop, open **Files** and select a camera clip. Leave the indexer running after an update so it can check earlier recordings too.

- **Listen.** Under **Audio & transcript**, choose a mic to hear it against the picture. Choose **Camera** for on-camera sound. **Combined transcript** brings the sources together. Click a line to jump to that moment. TX numbers identify transmitters. Listen before naming the speaker.
- **Find the recording.** Under **Synced audio**, click the arrow beside a mic to open the WAV at the matching point. **Synced videos** takes you back. If the playhead is outside the overlap, the link jumps to its start.
- **Check timing.** Field Lab matches overlapping camera and recorder timecodes. When several waveform measurements agree, it adjusts the offset and shows **Aligned automatically by sound**. If you see **Timing changes during take**, listen near both ends. One offset cannot correct drift throughout a take.
- **Fix a missing or late mic.** Connect both drives. Open **Adjust audio sync** or **Link a WAV recording**. Try **Check timecode again**. To set timing yourself, pick the recording and enter its start relative to the picture in seconds. Enter `-3` if the WAV started three seconds earlier. Choose **Link audio** or **Save offset**. **Use automatic sync** clears the override.

In Premiere, open **Field Lab → Synced Takes** and double-click the camera sequence. Each matching WAV has its own track trimmed to the overlap. All mics and usable camera sound start enabled. **S** solos a track and **M** mutes it. Field Lab silences only isolated timecode. A stereo clip containing both mic and tone stays enabled. Isolate the mic channel or mute that track if you hear the tone. Playing the original file can also play the tone.

Premiere links directly to a WAV on another connected ingest drive. If the recording goes offline, reconnect that drive. Leave both drives connected while editing or exporting.

Once Premiere confirms a save, you can edit the sequence. Later metadata changes preserve your mix. Late microphones join the existing sequence on new tracks when Field Lab can follow the cuts. For speed changes or ambiguous edits, look for a new sequence in **Synced Takes**. When an existing mic’s timing changes, use the new **Synced · Corrected** sequence for fresh edits. Later corrections get a number. Existing cuts and mixes keep their original timing. If a take is missing, open **Premiere** at the top of the Library. Choose the take and **Retry take**, or use **Restore a deleted synced take → Restore missing sequence** if you deleted it.

### Notes, tags and People

- Open **Notes** and type. You can switch clips immediately. Field Lab saves as you type and retries interrupted requests. **Saved** means the project has the note. If the drive is disconnected, return to the same browser and address to recover the draft. Select **New note** to start another.
- Leave **From** and **To** empty for a whole-clip note. To mark a range, use **Set in** and **Set out** at the playhead, or type seconds, `01:23` or `00:01:23.500`. You can change the range later.
- Save the source clip's tags and notes first. In **Notes**, choose **Copy tags and notes from** the previous filename, or **Apply tags and notes to following clips**. Select the first and Shift-click the last checkbox for a range. Check the filenames before applying. The list uses filename order in this folder. Up to 500 targets can receive saved tags and operator notes. **Include timed notes** requires ranges that fit every receiving clip. **Undo last copy** refuses to overwrite conflicting later changes.
- Open **People**. If several drives are connected, choose the drive you want to edit. Select one person, type a name and choose **Save name**. Wait for **Name saved**. If the reply is interrupted, leave the page open. Field Lab checks the saved name automatically. If your entry is still pending, check the name before saving again.
- To group matching people, check their cards, type a name under **Combine as** and choose **Combine … selected**. To join an existing person, select **Combine with** beside their name. Typing a matching name alone keeps the people separate. If you just combined the wrong people, open **Recent changes → Undo last change**.

### Free space on the ingest drive

The Library shows each verified clip once per drive. Expand **2 locations** under the clip title to see both paths. While the background check runs, new clips can appear separately. Grouping leaves every file on disk.

After transfers and backups finish, choose the connected drive in the Library and open **Duplicates**. AI indexing can keep running. Each row lists the extra file under **Delete** and its original under **Keep**. Let the card check finish. All eligible files start checked unless you have already changed the selection. Choose **Recordings**, **Camera previews** or **Empty files** to change a whole group. Checking a recording includes its matching preview. You can uncheck the preview separately. Uncheck any you want to keep, or choose **Deselect all** and tick individual copies. **Select all** checks the whole list again. For indexed recordings, use **Preview** to compare both locations. **Delete … permanently** applies only to checked copies. The count and size update as you choose. Shared storage blocks and snapshots can reduce the space recovered. There is no Trash or Undo.

The card check covers dated folders on that drive. It can find an extra recording from a failed card even when the verified copy arrived later. It also finds matching LRF and LRV previews left by earlier cleanups. A failed transfer stays out of the index. **Empty files** lists zero-byte files from documented failed transfers with a nonempty counterpart. They contain no footage and take up no media space.

For indexed recordings Field Lab keeps the earliest OffShoot transfer, using dated folders and card order when transfer times are missing or tied. It compares each later file byte for byte with the retained original, checks the recorded SHA-256 and checks that the original is still present and unchanged immediately before deletion. Missing or changed originals block removal.

Leave the list open while the timer runs. New duplicates found during indexing stay unchecked. When the check finishes, the Library shows how many copies it deleted and their total size. If cleanup stops partway through, it reloads the list and keeps the remaining selections. Check those before trying again.

You can delete verified copies while Premiere is closed, syncing or paused. On the next sync, Field Lab updates the paired project to use the originals. Clips may appear offline until then. Both clips can remain in the project so cuts using either one still work. If Premiere asks about missing media when opening the project, you can leave those clips offline and let the Field Lab panel reconnect them. For a microphone on another drive, connect both drives.

For manual imports, proxies, other projects or a clip that stays offline, open **Duplicates → Where to find originals for relinking**. Find the old path, then use **Link Media** in Premiere to locate the matching original. Field Lab leaves your manual links alone. If you requested a preview or selects sequence for a removed copy and it never appeared, request it again after sync. The next CCC run will see the changed card folders.

If interrupted, reconnect the drive and start Field Lab AI Progress. The next inventory restores any file whose deletion was interrupted before removal and updates the Library for completed deletions. Open **Duplicates** again to remove remaining copies.

### Export diagnostics

Double-click **Field Lab Library** on the Desktop and choose **Export diagnostics** in the header. If possible, do this while the problem is happening. Send the downloaded JSON to support with the time and what you clicked. If the Library won’t open, take a photo of **Field Lab AI Progress** and include the time.

The report covers the current session and brief summaries of up to three earlier sessions. It includes save outcomes, indexing progress, audio matches, duplicate counts and cleanup outcomes, Osmo previews, Premiere sync, storage and software versions. It may include clip filenames and timing corrections. It leaves out footage, note text, transcripts and credentials. The file stays on your laptop until you share it.

If Premiere paused while creating a bin, open the paired project and updated Field Lab panel in Premiere. In the Library choose **Premiere → Retry sync** and look for **Last save confirmed**. Keep the existing project and card contents intact.

For missing People or Tags in Premiere, leave the project drive connected and choose **Export diagnostics**. Premiere can be closed. The Library checks the last saved project without opening Premiere, saving edits or changing the cache. If a check can’t finish, the rest of the report still downloads.

For support, compare `premiere_search.panel_snapshot` (the last recorded panel check of managed assignments) with `saved_bins` (all matching project items per saved Field Lab query, including repeated queries and aliases). Their totals can differ. Check missing and unexpected members in each scope and use `panel_missing_sample` to trace specific misses. Unresolved examples lack a unique clip or query. The cache samples record file size and modification times at Premiere 27’s observed default location during this read. A quiet or absent file alone cannot establish a failed index. Unsaved changes and current live bin contents are outside this check.

For issues during sync, export while the Field Lab panel is open if possible. The report can include the expected and observed Premiere project IDs, whether the path matched, the number of matching clips, retry count and recovery decision. You can leave the project paired while support checks these details.

## Interrupted work and recovery

After a power loss or interruption, reconnect the configured drive. If AI Progress is open and waiting for the drive, it retries automatically. Otherwise, open Field Lab AI Progress to start the service. Use a unique volume name for each ingest drive. It reconciles sealed AI outputs with work still required. Completed clips are reused; pending clips resume. Unknown ingest folders need valid OffShoot verification evidence. Do not fabricate a success receipt to bypass that requirement.

`Waiting for project` means another local writer currently holds the project lock. The browser remains available while the indexer waits. If a wait outlasts one retry window, the ingest job stays pending and retries automatically; it does not become a failed ingest. Completed clip analysis remains sealed and is reused if index publication must retry. Stopping the service interrupts this wait promptly and leaves the queue resumable.

For an absent/replaced drive, inspect mount and UUID; reconnect the original volume or deliberately reconfigure for the replacement. For a full disk, leave originals and metadata in place, free unrelated storage and retry. For a download failure, leave the old release active and retry preparation when internet returns. For readiness/test failure, preserve the failed candidate and diagnostics and use the old release.

A code rollback changes executable files, not model/queue/project data. If a new release changes database schemas or analysis formats, its release notes must state whether the old release can read them. Backup/restore decisions must account for operator edits made after the update. Do not restore an old project database automatically.

## Maintainer releases

Maintain source in Git and promote a reviewed commit as a release/tag only after the automated failure tests, local offline check and disposable own-media test pass. Record the tested platform, model lock, runtime versions and any data compatibility changes. Field machines should install a stated release/commit, not an unreviewed moving branch. A code update and a model change are separate review decisions; model changes may need internet, storage and fresh indexing.

Tests on a development Mac establish only their recorded coverage. A fresh-machine install and first physical card transfer still need validation on the field laptop.

`status` shows deployment pointers and provenance. For live queue/backlog errors use the running local `/api/status` or `shared/runtime/status.json`; a saved status file can be stale after an interrupted process.


Unified People updates: follow [People migration and review](PEOPLE.md). Before first access, the application backs up the SQLite registry and verifies that migration leaves legacy evidence unchanged. Preserve the receipt; never restore an old database over later edits. Candidate activation must pass the data-capability downgrade guard. Validate naming, audio playback, visible/heard appearances and a saved/reopened review decision on a disposable project.

For an update that also changes to date-filter backups, use [recipient adoption](BACKUP-ADOPTION.md). Software activation and Desktop installation do not configure CCC tasks.

## More than one ingest primary

When a primary fills, follow [multi-primary cutover](MULTI-PRIMARY.md) using the repository's cutover skill. `primary` records UUID-owned roots and per-primary CCC sets; `cutover` coordinates a durable pending intent, supported OffShoot setup/readback, Backup binding, explicit validation and operator acceptance. Registration or reconnecting an old disk never selects it for ingest. Normal startup is blocked during a pending handover; start validation with `cutover validate`, stop it before `accept`/`finish`, then restart explicitly.

The shoot library keeps derived metadata, indices and still previews on the laptop so disconnected primaries stay searchable in the same Orama architecture. Originals remain on each volume; cached offline data is readonly. Person ownership remains per-primary. Preserve `shared/shoot.json`, per-primary assignment ledgers and library caches. This state requires `multi_primary: 1`; older unsupported writers cannot safely roll back into it. CCC remains the only backup copy engine; its tasks read the original primary roots directly. Configure/read back task endpoints and filters in supported CCC UI, never private app files.

### Using the internal Mac drive

For a local shoot, select the mounted Data volume at `/System/Volumes/Data` and a relative destination such as `Users/your-account/Movies/Shoot/Ingests`. Use the actual account name. Open the same folder in Finder under Movies. Field Lab recognizes both spellings of this location. Check the destination shown in OffShoot before a transfer. A second folder on this Mac does not provide a separate backup.

The doctor command reports software readiness separately. Overall readiness requires a configured, accessible ingest folder. Test a real transfer and a fresh Premiere save separately.

## Repair Premiere search

Open **Field Lab Library** on the Desktop and check the Premiere status at top right. If it offers **Repair Premiere search**, choose it when you can take a break from editing. Save your work and quit Premiere with ⌘Q. Leave the Library open and the project drive connected.

Field Lab checks the latest save again. If it still needs repair, Field Lab makes a dated backup beside the project and moves only that project's Adobe search cache into a separate folder under `~/Library/Application Support/Field Lab/Search Repairs`. Allow space for the backup and a fresh index. Leave other projects and caches alone.

When the Library asks, reopen the same project in Premiere. Give Premiere time to rebuild search. Press ⌘S when prompted. The Library checks the saved results. If it can't confirm them, choose **Export diagnostics**. Keep working in the original project. The backup is for recovery only.
