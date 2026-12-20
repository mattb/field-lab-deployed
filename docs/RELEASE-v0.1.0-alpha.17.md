# v0.1.0-alpha.17 — Timecode detection and automatic transcript recovery

Save your Premiere project and wait for a break between transfers and backups. Connect the ingest drive. While online, paste this into Codex.

```text
Update this laptop’s Field Lab installation from https://github.com/mattb/field-lab-deployed
```

- Field Lab now uses libltc to detect recorded timecode. Codex installs it through Homebrew when available. The built-in decoder keeps indexing working offline if installation or loading fails. Export diagnostics shows which decoder is active.
- Open **Field Lab Library** from the Desktop and leave the laptop awake. The indexer automatically checks verified MOV, MP4 and WAV files with older empty transcripts, looks for timecode in more places and retries transcription. A clip that still has no speech can be reused on later starts. No new ingest, index reset or model download is needed from alpha.16.
- Open your existing Premiere project and leave the Field Lab panel on automatic sync. The attached panel is unchanged at 0.1.7. Existing ingest destinations and CCC tasks stay in place.

Both decoders matched a camera recording and four DJI microphones in local testing. Check the installed decoder and Premiere save on the field laptop. Software rollback leaves saved results in place.

[Update procedure](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.17/docs/UPDATE.md) · [Release history](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.17/CHANGELOG.md)
