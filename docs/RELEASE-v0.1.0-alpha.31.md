# v0.1.0-alpha.31 — Find missing tags and match mic recordings

- Open **Tags → Missing tags** for the Library, or **Missing tags in this folder** for a day or card. Choose **Groups to check**. Fill gaps in the checklist or open a thumbnail to watch and tag one clip at a time. **No Team** counts when it belongs to Team. Use **Undo** to reverse the last review addition.
- Field Lab checks the recorded timecode tone and the camera’s own clock. It can recover from a damaged section of tone and use shared sound to correct timing errors of up to 15 seconds on overlapping recordings. It also handles delayed card imports, midnight and differing frame rates.
- Check **Possible matches** to listen and link a WAV when the sound is inconclusive. Manual choices stay in place. Updated diagnostics help explain missing matches.
- In **Field Lab → Synced Takes**, look for **Synced · Corrected** when Field Lab adjusts a mic’s timing. Further corrections get a number. Your existing sequence keeps its cuts, mix and original timing.

## Updating

Use the [usual update request](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.31/docs/UPDATE.md). Reload the Library and leave ingest drives connected. Field Lab revisits older unresolved matches in the background. No new models, full reindex or database migration are needed. This revised alpha.31 includes Premiere panel 0.1.20. Save and quit Premiere before updating, then reopen your project and choose **Window → UXP Plugins → Field Lab** with automatic sync on. Rolling back preserves saved tags and restores the older matching rules on catalog rebuild.

## Verification

Local tests covered Lake Bonney footage in Chrome, a 1,000-clip checklist and a Ninja recording with four DJI WAVs. All four microphones aligned with the tone present and muted, with five-second clock errors and with a damaged tone segment. A 100-second clock error stayed unlinked. In Premiere 2027, panel 0.1.20 saved a corrected sequence with four separate mic tracks and preserved the original cuts and mute. Confirm the affected recordings and next Premiere save on the field laptop.
