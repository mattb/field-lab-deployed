# v0.1.0-alpha.20 — Free up space with Premiere closed

In **Library → Duplicates**, select the later copies you want to remove. Use **Preview** to compare a pair. Check the number of copies and space shown on the delete button, then choose **Delete permanently**. Field Lab keeps the earliest ingest and compares every byte before removing each selected copy. Deletion is permanent.

You can leave Premiere closed or sync paused. Clips that used a deleted copy may show **Media Offline** until the next sync. Open the paired project and Field Lab panel with sync on to reconnect Field Lab clips. For other projects or manually linked clips, expand **Where to find originals for relinking** in Duplicates and use **Link Media** in Premiere. If a preview request was canceled during cleanup, select the clip again after sync.

## Update

Between transfers, save your work and quit Premiere. Connect the ingest drive and paste this into Codex while online.

```text
Update this laptop’s Field Lab installation from https://github.com/mattb/field-lab-deployed
```

Update the Library and existing Premiere panel together. This includes panel 0.1.10. The update preserves the pairing, ingest destination and backup tasks. It deletes no footage.

## Verification

Tests covered selective deletion, interruption, late sync and reconnected drives. In a disposable Premiere project, both clips linked to the surviving file after the bridge reconnected. Premiere stayed open during that test. Verify the installed panel and a fresh save on the recipient laptop using the [update procedure](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.20/docs/PREMIERE-UPDATE.md).
