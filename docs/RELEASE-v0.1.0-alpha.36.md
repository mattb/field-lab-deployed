# v0.1.0-alpha.36 — Keep Premiere searches up to date

People and Tag changes could appear in Premiere while the saved project still showed older results. Panel 0.1.23 checks changed searches before saving. The Library checks saved results independently, including when you return to a project.

Follow the [usual update](UPDATE.md), reopen the paired project and choose **Window → UXP Plugins → Field Lab**. Refresh the Library. If the Premiere status offers [Repair Premiere search](OPERATIONS.md#repair-premiere-search), choose it and follow the prompts. It backs up your latest work and lets Premiere rebuild this project's search data. You keep editing the same file.

No media reanalysis, model downloads or database migration from alpha.35. OffShoot, CCC and pairing stay unchanged. Rolling back the software leaves Premiere saves and backup files intact. Verify the field project's saved results separately.

[Premiere 27.0.0 validation](PREMIERE-PRODUCTION-VALIDATION.md) covered twelve syncs on a field project copy, a separate repair and reopen, and two journal-confirmed saves on 1,000 synthetic clips. The updated workflow still needs verification on the recipient laptop.
