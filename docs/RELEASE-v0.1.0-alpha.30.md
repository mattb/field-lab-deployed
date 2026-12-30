# v0.1.0-alpha.30 — Local time in the Library

Clip cards and details now show recording and file creation times in the laptop’s time zone. The Library uses the daylight saving rules for the date of the clip. In New Zealand, a file created at 12:25 UTC on 30 November 2026 shows as 01:25 NZDT on 1 December.

Ingest folder dates and camera clocks with no time zone stay as recorded. This changes only the display. It leaves original files, timecode, microphone sync and Premiere projects alone.

## Updating

Use the [usual update request](https://github.com/mattb/field-lab-deployed/blob/v0.1.0-alpha.30/docs/UPDATE.md). Reload open Library tabs after updating or changing the Mac’s time zone. Existing clips update immediately. No rescan is needed. Premiere panel 0.1.19 is unchanged.

## Verification

The viewer tests cover midnight, daylight saving changes and unzoned recorder times. Chrome checks confirmed the same clip displayed correctly in Auckland and Los Angeles while its ingest date stayed fixed. Check one familiar clip on the field laptop after updating.
