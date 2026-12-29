# Field Lab alpha.29 — Faster People tagging and Premiere repairs

- Add several people to a clip in succession. Name suggestions stay available while the Library refreshes.
- See recording dates and times where the camera provides them. File creation dates and ingest dates have separate labels.
- Premiere revisits existing People and Tag assignments before reading transcripts. The Library reports how many matches Premiere returned.
- Open a transcript moment in Premiere 2027 without saving timeline edits. If Premiere skips a recording, other clips keep syncing. Use **Update Premiere** to retry the file once Premiere can read it.
- Setup recognizes the Mac’s internal Data volume and gives OffShoot time to finish applying settings.

## Updating

Save and quit Premiere and let any transfers finish. Use the [usual update request](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.29/docs/UPDATE.md). Update the Library and panel 0.1.19 together. Reload open Library tabs. Open the existing paired project, choose **Window → UXP Plugins → Field Lab** and leave automatic sync on. Keep the existing pairing, ingest destination and backups. No retagging or media scan is required.

## Verification

Automated checks covered a saved alpha.28 project with missing matches, interrupted repairs and slow name lookups. In Premiere 27.0.0 the installed panel recovered a rejected test clip after replacement, preserved a timeline cut and matched all four People and three Tag assignments in a seven-clip project. Confirm the next save and actual matches on the field laptop. If any are missing, use **Export diagnostics** in the Library. The report includes match counts and recent People request timings.
