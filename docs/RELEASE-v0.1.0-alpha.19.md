# v0.1.0-alpha.19 — Premiere sync recovery and Search Bins

Save your Premiere work, quit Premiere and wait for a break between transfers and backups. Connect the ingest drive and paste this into Codex while online.

```text
Update this laptop’s Field Lab installation from https://github.com/mattb/field-lab-deployed
```

Open **Field Lab Library** from the Desktop. Open your usual project and the Field Lab panel in Premiere with automatic sync on. If Premiere offers **Reopen** after a crash, choose it and review your recovered edits.

- Field Lab automatically retries a sync stopped by the old project replacement warning when it has a previous confirmed save. Keep your existing pairing. If only some clips match, check the project before choosing **Use this project**.
- Search Bins now pick up clips Premiere missed on first import. Field Lab checks each bin before confirming the save.
- If a preview command or duplicate cleanup stopped because the project ID changed, try that action again after sync finishes.
- If sync still stalls, choose **Export diagnostics** in the Library while the panel is open. The report now includes project ID and clip matching details.

The update includes [Premiere panel 0.1.9](PREMIERE-UPDATE.md). No new models or footage analysis are needed from alpha.18. The update preserves the ingest destination and existing backup tasks.

Local testing used disposable projects in Premiere 26.2.2. The project ID stayed stable after forced termination, so the changed-ID test used a deliberately different expected ID. A fresh import and cold reopen verified all four Search Bins. Confirm a new save on the field laptop after updating.
