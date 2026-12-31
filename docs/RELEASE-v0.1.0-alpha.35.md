# v0.1.0-alpha.35 — Diagnose missing Premiere Search Bin matches

The Library can now check which clips made it into the saved People and Tag bins. It compares saved clip metadata with bin contents, includes the last recorded panel counts and samples the local Premiere metadata cache. This update gathers evidence. It leaves the bins and cache unchanged.

## Update and check

Use the [usual update](UPDATE.md). From alpha.34, keep the existing 0.1.22 panel. Earlier installations follow the same guide and update older installed panels to 0.1.22. Preserve pairing, project edits, footage, OffShoot and CCC settings.

Connect the project drive and double-click **Field Lab Library** on the Desktop. Reload an existing Library tab. Choose **Export diagnostics** and share **Field-Lab-diagnostics.json** with support. Premiere can stay closed. The export works offline and reports any checks it could not finish.

No new models, database migration or reindex from alpha.34. Rolling back removes the new diagnostic section. We checked 37 local Premiere 27 project snapshots. The cause on the field laptop remains unconfirmed.
