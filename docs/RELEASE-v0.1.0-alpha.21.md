# v0.1.0-alpha.21 — Premiere sync after recovery

Field Lab can pick up queued footage when Premiere recovers your project. Leave the original project and the Field Lab panel open with automatic sync on. If you switch to another edit, sync picks up when you return.

- New footage saves first. Notes, transcripts and synced takes follow. You can start cutting while Search Bins fill in.
- Move your bins and rename your clips. Field Lab follows them and preserves your marker timing and transcript corrections.
- One offline or edited clip no longer stops the next card. Open **Details** to see which clips stayed unchanged. If the edits are yours, carry on. After reconnecting footage, open **Field Lab Library** on the Desktop and choose **Premiere → Update Premiere**.

## Updating

Save your edits, quit Premiere between transfers and connect the ingest drive. Paste this into Codex while online.

```text
Update this laptop’s Field Lab installation from https://github.com/mattb/field-lab-deployed
```

Update the Library and existing Premiere panel (0.1.11) together. Keep the pairing, project, ingest destination, queue and backup tasks. Follow the [Premiere update procedure](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.21/docs/PREMIERE-UPDATE.md). Confirm a new save on the field laptop separately from installation.

## Verification before release

A disposable Premiere Pro 26.2.2 project on the development Mac matched 637 of 789 prior clips after a simulated project ID change and 152 real relinks. Automatic sync saved two successive revisions. After reopening, all 791 clips were online once Premiere finished loading. The editor's one-frame marker shift, transcript correction and all 152 relinks survived. Both incoming clips were present. The new transcript and notes arrived.

The tests used synthetic media and a development extension. The recipient's project, installed panel and Premiere version still need a fresh save after deployment. Existing queued work can recover automatically. Keep the current pairing.
