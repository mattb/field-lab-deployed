# v0.1.0-alpha.33 — Premiere Search Bin repairs

Field Lab now clears old Search Bin matches when you remove the last tag or person from a clip. It automatically retries an older save with missing or extra matches and checks the actual clips in Premiere. You can keep editing your existing project without retagging footage.

## Update and check

1. Save your work and quit Premiere. Use the [usual Field Lab update](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.33/docs/UPDATE.md). This updates existing panels to 0.1.21. Reload the Library.
2. Reopen your existing project in Premiere. Choose **Window → UXP Plugins → Field Lab** and leave automatic sync on.
3. After the new save, open **Details**. Compare the confirmed and expected matches for People and Tags. Open **Field Lab → People** and **Field Lab → Tags** in the Project panel and spot-check a familiar clip.
4. If matches are missing, choose **Export diagnostics** at the top right of the Library and share the JSON file. It includes repair counts when a refresh was attempted.

From alpha.32, no new models, database migration or full reindex are required. Your ingest destination, backup settings and project pairing stay in place. A software rollback leaves saved project changes intact. The portable editing SSD workflow remains a plan.

## Verification

In [Premiere 27.0.0 testing](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.33/docs/PREMIERE-PRODUCTION-VALIDATION.md#premiere-2700-search-bins), the update repaired 34 affected clips in a 1,000-clip project. Four consecutive saves returned all 585 tag and 186 People matches with no extras. The larger field shortfall was simulated separately. Its recovery still needs confirmation in the original project. This release does not address separate transcript read failures.
