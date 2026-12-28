# Field Lab alpha.26 — Premiere sync recovery and better face grouping

- A marker or transcript running past the end of a clip can no longer hold up the rest of the shoot. Field Lab retries automatically after restart. The original Library notes and analysis stay intact.
- **Update Premiere** shows when the update is queued and when Premiere saves it. The Library shows the People bin count after a successful sync.
- Apple Vision helps find faces in profile and behind sunglasses. Field Lab uses multiple views to reduce duplicate People entries. Existing footage is not rescanned automatically.

## Updating

Use the [usual update request](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.26/docs/UPDATE.md). Reload the Library. Open your existing project in Premiere 25.6.6 and choose **Window → UXP Plugins → Field Lab**. Leave automatic sync on. Look for a fresh save in the Library, then expand **Field Lab → People** in Premiere’s Project panel.

The panel stays at 0.1.14. Clips with changed links, existing edits or unavailable details may still be left unchanged. Export diagnostics now includes up to 24 timing examples with clip filenames. Check filenames before sharing. The update preserves pairing, pending work, ingest settings and CCC tasks. Rolling back software leaves saved metadata and Premiere edits in place.

## Verification

A disposable Premiere 25.6.6 project reproduced the stall at revision 3. The updated Library automatically queued revision 4. The native adapter saved it through a test harness. Both People bins and the editor’s cut were verified after reopening. The browser test used simulated save receipts. Verify the next save on the recipient Mac.
