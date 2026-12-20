# Install and maintain Field Lab

Field Lab runs locally on an Apple Silicon Mac. OffShoot Pro copies and verifies complete cards; Field Lab queues and indexes only verified ingests; CCC can later copy the media and `_DIT_NOTES` to a second drive. This repository includes no footage, face/voice labels, project database or prebuilt dataset. Use your own media for smoke tests.

First installation needs internet and at least 65 GB free for model downloads, installed generations, caches and build tools. [Model roles](MODELS.md) keep Qwen3.5-4B on the ingest path and load Qwen3.8-27B for agentic chat. The currently supported deployment target is Apple Silicon with macOS 27 or later, plus Xcode Command Line Tools (including Swift). Install and activate OffShoot Pro 26.3 or later separately. Install CCC separately if it will be used. The installer does not purchase apps or licenses. Older Macs/macOS versions have not been validated by this deployment.

Use the copy/paste [first-install prompt](prompts/FIRST-INSTALL.md) or [field-update prompt](prompts/FIELD-UPDATE.md) in Codex. They ask Codex to inspect the actual machine and run the checked-in scripts rather than infer settings from a development machine.

## Commands used by the prompts

Run these from the reviewed source checkout. All paths containing spaces must stay quoted. The shell entry point downloads a checksum-pinned Python first, so an existing development Python or virtualenv is not required.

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

Premiere can import clips once their durations are available. The first update can contain just the footage and your notes. Later updates add transcripts and AI markers as they become available. If AI pauses, you can keep watching footage and writing notes. Leave the paired Field Lab panel open with automatic sync enabled. If Premiere was closed, let it save the pending revision and catch up with subsequent changes. Check the saved revision and clip count before assuming all clips arrived.

### DJI Osmo 360

Open **Field Lab Library** on the Desktop, expand **Files** and choose the date and Osmo card. Each .OSV recording appears once. Keep the matching .LRF beside it for faster playback. Drag the picture or use the arrow keys to look around, use + and − to zoom and choose **Reset view** to return to the starting direction. Notes use the recording time.

The local Library reads short sections from the original if the proxy is missing or unsupported. Allow a few seconds after seeking. The preview joins both lenses approximately. For final stitching and stabilization, open the original in DJI Studio and export an MP4 for Premiere. The automatic Premiere bridge skips raw OSV recordings.

On startup Field Lab checks previous verified transfers again. If a card is still missing, check the transfer in OffShoot and export diagnostics from the Library before copying it again.

### Camera timecode and separate microphones

Ingest the camera card and each mic card with OffShoot in any order. Open the Library from **AI Indexer → Open Library**. Select the video and look below the player for **Synced audio**. Click a microphone to hear that recording at the corresponding moment. On the WAV, **Synced videos** takes you back to the matching takes. If the playhead is outside the overlap, the link takes you to its start.

Open **Transcript** and select **All sources**, **Camera** or a mic. Click a line to jump to that point in the video. Two mics can pick up the same sentence. Each line shows its source. TX numbers identify transmitters, so check the recording before assigning a speaker name. Filtering the transcript leaves the player on the camera audio.

The Library removes detected timecode from its listening preview and speech analysis. **Original file** still carries the tone. Static exports include an extra listening copy for detected timecode videos. Premiere keeps the separate source clips in **Field Lab → Media**.

In Premiere, open **Field Lab → Synced Takes** and double-click the sequence named for the camera file. Each matching WAV has its own audio track, trimmed to the part that overlaps the picture. Use **S** to solo a mic or **M** to mute it. The disabled camera timecode clip stays silent when copied into an edit. When Premiere combines the tone and shotgun into one stereo clip, Field Lab leaves both channels enabled for editing. You will hear the tone until you isolate the mic channel or mute that track. If Premiere exposes separate channels, you can also hear the camera mic. Playing a master from **Media** can still play the tone.

After the first confirmed save, you can change the mix and edit the sequence. Later metadata updates leave it alone. If a new mic card adds matches, look for a new sequence with the higher recording count. The earlier sequence stays available. After installing the updated panel, restart Premiere and reopen **Field Lab** with the paired project active.

Field Lab checks the opening two seconds of MOV and MP4 audio for continuous LTC. It matches the clock against Broadcast WAV sample timestamps across all card folders on the same primary for the same recording day. The time ranges must overlap and stated frame rates must agree. A delayed card dump can still match when the original file date survives. A clock reset during the day can create ambiguous overlaps. Missing timestamps, a late tone start or a wrong recording date can prevent a match.

After an update, leave the indexer running. It checks existing recordings in the background and queues fresh analysis for newly detected timecode videos. New links appear as the recordings and durations become available. Transcripts can arrive later. If a mic is missing, check that both files appear in the Library and use **Export diagnostics**. The report includes audio check, link and transcript counts.

### Notes, tags and People

- Open **Notes** and type. You can switch clips immediately. Field Lab saves as you type and retries interrupted requests. **Saved** means the project has the note. If the drive is disconnected, return to the same browser and address to recover the draft. Select **New note** to start another.
- Leave **From** and **To** empty for a whole-clip note. To mark a range, use **Set in** and **Set out** at the playhead, or type seconds, `01:23` or `00:01:23.500`. You can change the range later.
- Save the source clip's tags and notes first. In **Notes**, choose **Copy tags and notes from** the previous filename, or **Apply tags and notes to following clips**. Select the first and Shift-click the last checkbox for a range. Check the filenames before applying. The list uses filename order in this folder. Up to 500 targets can receive saved tags and operator notes. **Include timed notes** requires ranges that fit every receiving clip. **Undo last copy** refuses to overwrite conflicting later changes.
- Open **People**. If several drives are connected, choose the drive you want to edit. Select a person or check several matching cards. Start typing a name. Choose **Combine with** beside an existing person to bring their faces, voices and notes together. Typing the same name without selecting the suggestion lets two people share a name. Use the People history to undo a mistaken combination.

### Free space on the ingest drive

The Library shows each verified clip once per drive. Expand **2 locations** under the clip title to see both paths. While the background check runs, new clips can appear separately. Grouping leaves every file on disk.

After transfers, indexing and backups finish, choose the connected drive in the Library and open **Duplicates**. Each row lists the extra file under **Delete** and its original under **Keep**. **Delete … permanently** covers every row in that table. The size shown is the total file size. Shared storage blocks and snapshots can reduce the space recovered. There is no Trash or Undo.

Field Lab keeps the earliest OffShoot transfer, using dated folders and card order when transfer times are missing or tied. It compares each later file byte for byte with the retained original, checks the recorded SHA-256 and checks that the original is still present and unchanged immediately before deletion. Missing or changed originals block removal. If you paired a Premiere project, open it and leave the Field Lab panel on automatic sync. Wait for pending updates to save. During cleanup, leave the project open and avoid editing until the Library reports how many files it removed.

Field Lab checks every proposed removal in the paired project, including paths it never imported. Premiere reconnects the existing Field Lab clips to the original and saves. Both clip names can remain in the bin so existing edits keep working. Later changes to the recording update both clips. If a manual import or proxy still uses the copy, or Premiere cannot verify the save, Field Lab keeps the files. Check the panel and reconnect that media to the original before retrying. Field Lab can only check the paired project. Older project backups and other projects may need manual relinking. The next CCC run will see the changed card folders.

If interrupted, reconnect the drive and start Field Lab AI Progress. The next inventory restores any file whose deletion was interrupted before removal and updates the Library for completed deletions. Open **Duplicates** again to remove remaining copies.

### Export diagnostics

While the slowdown is happening, choose **Export diagnostics** in the Library header. Save the JSON download and record the time and action that stalled. Export before restarting Field Lab. The report covers the current service session. It includes recent save outcomes and timings, work in progress, duplicate counts, Premiere revisions and the last reported import step, worker health, file limits, free space and software versions. A dropped reply means the browser may have missed the confirmation. Use **Reload People** to check the saved name. If Premiere paused while creating a bin, open the updated Field Lab panel with the paired project open, then choose **Premiere → Retry sync** in the Library. Check for a confirmed save. It omits footage, paths, note contents, transcripts, names and credentials. It stays on the laptop until you choose to share it. If the local server cannot respond, capture the AI Progress window and the time instead. Do not reset the project or erase a card to troubleshoot.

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
