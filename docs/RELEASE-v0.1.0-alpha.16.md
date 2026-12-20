# v0.1.0-alpha.16 — Audio sync, 360 editing and footage totals

Save your Premiere project and wait for transfers and backups to finish. While online, paste this into Codex on the field laptop.

```text
Update this laptop’s Field Lab installation from https://github.com/mattb/field-lab-deployed
```

The update includes **Field Lab for Premiere 0.1.7**. Keep the current project and pairing. After the panel update, reopen Premiere, your project and the Field Lab panel. Leave automatic sync on. Check for a confirmed save in the Library.

- In **AI Indexer → Open Library**, see total video time beside the project title. Verified repeats count once.
- Play a microphone with the picture, filter the combined transcript or search for words spoken on a separate recording.
- Timecode matches work across cards, midnight and connected ingest drives. Consistent waveform measurements correct small offsets. Use **Adjust audio sync** to override a match.
- In **Field Lab → Synced Takes**, use **S** to solo a mic. All mics and usable camera channels play together. Only clearly isolated timecode is muted. Combined stereo may still carry the tone.
- Late mics follow supported edits. When timing changes or cuts are ambiguous, Premiere gets a separate take. You can retry or restore individual takes.
- Keep both drives connected when working with a linked WAV on another drive. Premiere references the original in place.
- Osmo 360 gets smoother viewing and automatic panoramic editing copies for Premiere. Allow about 1.5 GB per hour. Use DJI Studio for the final calibrated stitch.
- People saves recover from dropped replies. Duplicate cleanup shows what is waiting. Diagnostics include earlier sessions.

Leave the indexer running to check existing recordings and repair affected analysis. No new models or full reindex are needed from alpha.15. Existing OffShoot and CCC settings stay in place. Software rollback cannot undo saved edits or make older versions interpret new sync decisions.

Local Premiere testing covered a real camera recording, four DJI WAVs, late microphones on an edited cut, a 360 editing copy and reopening the saved project. Two local folders simulated separate drives. Verify the installed panel and actual drives on the field laptop.

[Update procedure](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.16/docs/UPDATE.md) · [Release history](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.16/CHANGELOG.md)
