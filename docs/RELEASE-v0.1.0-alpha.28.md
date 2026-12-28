# v0.1.0-alpha.28 — Recover People and Tag matches in Premiere

Field Lab automatically revisits earlier clips when you reopen your project. It can add a clip to People and Tag Search Bins even when a marker, note or transcript needs to stay as it is. **Details** shows how many matches Premiere returned after saving.

## Updating

Save and quit Premiere. Use the [usual update request](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.28/docs/UPDATE.md) to update the Library and panel together. Reopen your existing project in Premiere 25.6.6 and choose **Window → UXP Plugins → Field Lab**. Leave automatic sync on. No re-pairing, retagging or media scan is needed.

## Verification

A simulated 935-clip project covered 216 metadata failures, five edited clips and 43 changed links. In a separate 220-clip test project, Premiere 25.6.6 recovered all 216 deliberately skipped clips. After reopening, 440 Tag and 217 People matches were verified against the expected clip identities. The edited cut and marker were preserved. Confirm the new save and Search Bin matches on the recipient laptop. Offline or differently linked footage may still be absent.

During repeated bulk retagging in the test project, Premiere sometimes kept extra results in a previously used Search Bin after its last assignment was removed. Details reports extra matches observed at save time. The Library still has the current assignments.
