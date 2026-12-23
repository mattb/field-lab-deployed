# Field Lab disk and processing costs

These estimates use the checked-in defaults. Actual totals depend on clip count, duration, number of audio streams, and how often the project changes. Sizes use decimal units. The estimates cover Field Lab. OffShoot transfers, CCC backups, DJI Studio exports and Adobe's own caches are separate.

## What happens during a shoot

| Work | What remains | Temporary work |
| --- | --- | --- |
| Discovery and identification | File list, ingest receipts, queue and progress records. A content fingerprint lets Field Lab reuse analysis and identify duplicates. | One full read of each uncached original, including OSV. Hashing does not decode footage. |
| Osmo 360 | One Library entry per OSV. The camera supplies the matching LRF. Field Lab creates no stitched video and skips 360 clips in new Premiere snapshots. | The browser decodes the LRF and projects the view on the GPU. Analysis samples that LRF. Missing LRF leaves the original listed. Keep both camera files together. |
| Picture analysis | Per analysis profile, up to 12 highlight images and 24 face crops per clip with captions and identity data under `_DIT_NOTES/.objects`. Older analysis profiles can remain. | A small candidate JPEG about every two seconds. An hour of footage means about 1,800 frame requests plus extraction of selected stills. Comparing all unique candidates in one long recording can be expensive. |
| Sound and speech | Transcripts, speaker information, clock measurements and microphone associations. | Temporary 16 kHz mono PCM takes about 115 MB per hour per audio stream. Speech and speaker analysis share it. Timecode checks and waveform matching also read short audio windows. |
| Playback | No persistent playback conversion. | Ordinary clips stream directly. Timecode-clean playback can re-encode picture up to 4K plus cleaned audio in four-second sections in memory. Closing a connection stops in-flight conversion. |
| Search and annotation | Project SQLite database, notes, tags, People, catalog and search vectors. The primary retains up to three published catalog generations during normal operation. | A new generation is built before older ones are retired. |
| Offline Library on laptop | Up to three cached generations per primary with catalog, search data, stills and face images. Original footage stays on the drives. | A refresh can temporarily copy the project database, copy and checksum images and build another generation. Even a database change can trigger this work. |
| Premiere | The project, sync requests and receipts, markers and transcripts. History in SQLite includes full snapshots and has no automatic pruning. Folder pairing overwrites a small activity record for support. | Changed projects may require a full inventory. Idle panel polls check the queue without calling the Premiere project API. Previously queued operations may still complete. Keep any existing `_DIT_NOTES/osmo-proxies` referenced by earlier edits. |
| Duplicate cleanup | The earliest retained recording, cleanup history and associations. | For 204.66 GB of candidates, the final byte comparison reads about 409 GB across both sides. No additional full media copy is created. |
| Support | A bounded diagnostic history, application logs and any JSON reports you export. Service and chat logs can accumulate. | Playback diagnostics are collected in memory. The export omits media paths from playback and panel activity. |

## Installation and occasional tasks

The full locked model set occupies about 22.7 GB. Installer downloads may also occupy about 22.3 GB in the laptop cache, plus runtime and conversion tools. Unchanged models are shared across compatible releases. Existing releases and configuration backups can remain for rollback.

Explicit reindexing and certain People migrations can save a complete database backup. A static Library export can copy all included footage and create additional listening copies for timecode recordings. Neither is part of ordinary browsing.

## Priorities for future savings

Measure cache refreshes and journal size before changing retention. The largest opportunities are reusing unchanged images across offline generations, avoiding refreshes for unrelated database writes, batching candidate extraction and compacting old saved Premiere operations while retaining edit and recovery evidence. No automatic cleanup of historical files is included in this change.
