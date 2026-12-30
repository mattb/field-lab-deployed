# Field Lab disk and processing costs

These estimates use the checked-in defaults. Actual totals depend on clip count, duration, number of audio streams, and how often the project changes. Sizes use decimal units. The estimates cover Field Lab. OffShoot transfers, CCC backups, DJI Studio exports and Adobe's own caches are separate.

## What happens during a shoot

| Work | What remains | Temporary work |
| --- | --- | --- |
| Discovery and identification | File list, ingest receipts, queue and progress records. A content fingerprint lets Field Lab reuse analysis and identify duplicates. | One full read of each uncached original, including OSV. Hashing does not decode footage. |
| Osmo 360 | One Library entry per OSV. The camera supplies the matching LRF. Field Lab creates no stitched video and skips 360 clips in new Premiere snapshots. | The browser decodes the LRF and projects the view on the GPU. Analysis samples that LRF. Missing LRF leaves the original listed. Keep both camera files together. |
| Picture analysis | Per analysis profile, up to 12 highlight images and 24 face crops per clip with captions and identity data under `_DIT_NOTES/.objects`. Older analysis profiles can remain. | Every two seconds the sampler asks for a keyframe. It groups seeks into batches and prioritizes time coverage and visual changes on long recordings. At default settings Vision compares at most 192 distinct candidates per clip. |
| Sound and speech | Transcripts, speaker information, clock measurements and microphone associations. | Temporary 16 kHz mono PCM takes about 115 MB per hour per audio stream. Speech and speaker analysis share it. Timecode checks and waveform matching also read short audio windows. |
| Playback | No persistent playback conversion. | Ordinary clips stream directly. When the camera has one known stereo track with timecode on one side, the browser can send the microphone to both speakers. Unsupported formats and more complex channel layouts use cleaned four-second sections in memory. On compatible Macs, H.264 and HEVC up to 4K can pass frames directly from the hardware decoder to the encoder. Closing a connection stops in-flight conversion. |
| Search and annotation | Project SQLite database, notes, tags, People, catalog and search vectors. The primary retains up to three published catalog generations during normal operation. | A new generation is built before older ones are retired. |
| Offline Library on laptop | Up to three cached generations per primary with catalog, search data, stills and face images. Original footage stays on the drives. | Unrelated journal writes skip the rebuild. A Library change still takes a temporary SQLite snapshot. The cache reuses unchanged images and, on metadata-only edits, the catalog and vectors via local hard links where available. It falls back to copying where necessary. No hard link points to a primary drive. |
| Premiere | The project, sync requests and receipts, markers and transcripts. History in SQLite includes full snapshots and has no automatic pruning. Folder pairing overwrites a small activity record for support. | Changed projects may require a full inventory. Idle panel polls check the queue without calling the Premiere project API. Previously queued operations may still complete. Keep any existing `_DIT_NOTES/osmo-proxies` referenced by earlier edits. |
| Duplicate cleanup | The earliest retained recording, cleanup history and associations. | For 204.66 GB of candidates, the final byte comparison reads about 409 GB across both sides. No additional full media copy is created. |
| Support | A bounded diagnostic history, application logs and any JSON reports you export. Service and chat logs can accumulate. | Playback diagnostics are collected in memory. The export omits media paths from playback and panel activity. For Premiere timing repairs it includes up to 24 examples with clip filenames, original times and clip durations. Check filenames before sharing. Folder paths, transcripts and note text stay out of those examples. |

## Installation and occasional tasks

The full locked model set occupies about 22.7 GB. Installer downloads may also occupy about 22.3 GB in the laptop cache, plus runtime and conversion tools. Unchanged models are shared across compatible releases. Existing releases and configuration backups can remain for rollback.

Explicit reindexing and certain People migrations can save a complete database backup. A static Library export can copy all included footage and create additional listening copies for timecode recordings. Neither is part of ordinary browsing.

## Storage after an update

Existing analysis stays usable. Earlier cached generations remain available offline. The first refresh with the primary connected may rebuild an older cache once. Later refreshes reuse local files. Existing cache retention still applies, so space savings accumulate as older generations retire.

Project database snapshots for the offline Library, retained Premiere history and the installer download cache can still consume significant space. No automatic deletion of history, installed models or earlier editing copies is part of these optimizations.

Opening **Duplicates** checks dated folders on the selected drive. Extra reads cover unindexed recordings with a possible size match and camera preview pairs. The Library remembers comparisons in memory for the session. Permanent deletion compares selected nonempty files again with their originals. Normal browsing does not trigger the folder check.

### Optional duplicate check

**Check duplicates on disk** reads one selected top-level folder on a connected primary. It skips hidden items, links to other paths and Field Lab’s private data. It compares nonempty files of equal size using fresh SHA-256 reads. For same-named MP4, MOV and M4V files with different contents, FFmpeg reads the encoded video and audio tracks without rendering. Matching tracks do not establish identical timing, metadata or edit decisions. OSV files never enter FFmpeg. No extra footage or index is created.

The results describe the files at the time of the check. Counts can overlap. Extra bytes are logical file sizes, not a forecast of recovered storage. Cleanup history can identify camera files beside removed originals by folder and stem. Up to five examples per finding can be included with explicit consent. The report otherwise excludes paths from this check. The standard report retains its usual clip-name policy.
