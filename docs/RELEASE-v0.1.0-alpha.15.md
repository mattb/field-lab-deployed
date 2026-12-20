# v0.1.0-alpha.15 — Synced microphones in the Library and Premiere

Save your Premiere project and wait for a break between transfers and backups. While online, paste this into Codex on the field laptop.

```text
Update this laptop’s Field Lab installation from https://github.com/mattb/field-lab-deployed
```

This update includes **Field Lab for Premiere 0.1.6**. Codex should update your existing panel. Keep your paired project. Restart Premiere after the panel update, open the project and the Field Lab panel, and leave automatic sync on.

- Open **AI Indexer → Open Library**. Under a video, **Synced audio** jumps to the matching moment on each mic. **Synced videos** takes you back.
- Choose **Transcript → All sources** or filter by camera or mic.
- In Premiere, open **Field Lab → Synced Takes**. Each matching WAV has its own editable track. Solo a track with **S**.
- Library previews mute detected timecode. In Premiere, separate timecode tracks are disabled. A combined stereo camera clip stays enabled so you can edit both channels. You may hear the tone on that track. Original files still contain the tone.
- Later mic cards can add a new take. Your earlier mix stays intact.
- **Export diagnostics** includes sync and transcript counts.

The indexer checks existing recordings in the background. Give it time to find same-day overlaps across card folders on the same primary. A continuous timecode signal at the start of MOV or MP4 audio and timestamped Broadcast WAVs are required. A clock reset can produce ambiguous matches. If you previously named speakers on a camera recording with timecode, check their labels after the new transcript appears. Cleaner audio can change the order of detected speakers. No model downloads or blanket reindex are needed from alpha.14. Ingest and backup settings stay in place.

The development panel was tested with a real camera recording and four WAVs in Premiere 26.2.2, including save, reopen and playback. Confirm the installed package on the field laptop with a fresh saved revision. Rolling back software leaves saved Premiere edits and project data in place.

[Update procedure](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.15/docs/UPDATE.md) · [Release history](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.15/CHANGELOG.md)
