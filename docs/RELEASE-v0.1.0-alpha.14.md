# v0.1.0-alpha.14 — Library recovery and Premiere sync

Wait for a break between transfers and backups. Save your work in Premiere. While online, paste this into Codex on the field laptop.

```text
Update this laptop’s Field Lab installation from https://github.com/mattb/field-lab-deployed
```

This update includes **Field Lab for Premiere 0.1.5** for existing panel users. Keep your paired project. Codex should install the attached CCX and check that Premiere saves a new revision. If Premiere paused during its first import, open the updated Field Lab panel and choose **Premiere → Retry sync** in the Library when prompted. Leave automatic sync on. Look for **Last save confirmed** and check that clips appear.

- **People** shows when a save is in progress or confirmed. If the connection dropped, choose **Reload People** to check your edit.
- **Export diagnostics** captures recent edits, worker health and sync failures without including names or footage. Export while the problem is happening, before restarting.
- **Duplicates** lists each extra copy beside the original. Cleanup is a separate permanent action. Keep the paired Premiere project and panel open for relinking. Other projects may still use those paths.
- **DJI Osmo 360** recordings appear as verified cards are checked again. Keep the LRF files with the originals. Drag inside the 360° preview to look around. For final stitching and stabilization use DJI Studio. Raw OSVs stay out of automatic Premiere imports.
- The running indexer retries temporary database access failures. The update preserves existing analysis, media, metadata, queue, OffShoot destination and CCC tasks. Allow internet access for the new browser dependency and the panel download. No full reindex is required from alpha.13.

The automated checks use disposable projects and a simulated Premiere host. Confirm the updated panel on the field laptop with a fresh saved revision. The earlier local Premiere trial covered relinking. It did not test this packaged build. Rolling back software cannot undo saved relinks or permanent deletions.

[Update procedure](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.14/docs/UPDATE.md) · [Release history](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.14/CHANGELOG.md)
