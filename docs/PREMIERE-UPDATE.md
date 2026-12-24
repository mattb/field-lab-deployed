# Update the existing Field Lab panel

Run this during the [normal update](UPDATE.md) on a laptop that already uses Field Lab with Premiere. Use the actual application home and the selected release checkout throughout. Keep the existing project, pairing, queue, edits and folder permissions. Skip this migration on laptops without the panel or a Premiere pairing. First-time setup has its own [installation procedure](PREMIERE-INSTALL.md).

## Prepare before going offline

Set `APP_HOME` to the managed application home found during discovery. Run the following commands in the pinned checkout. Read the JSON output after each command. Stop on a failure.

```sh
bash deploy/bootstrap.sh premiere --home "$APP_HOME" status
bash deploy/bootstrap.sh premiere --home "$APP_HOME" stage --version 0.1.9
```

Use the returned `candidate_id` as `CANDIDATE`. Inspect the Adobe registration with the returned UPIA executable and `--list all`. If an attempt is outstanding, run `bash deploy/bootstrap.sh premiere --home "$APP_HOME" reconcile` first. An unresolved attempt, unexpected registration, higher installed version, or different build at this version needs review. Leave the current installation intact. If the exact candidate is current and Adobe lists it as enabled, resume at verification.

Download the CCX from the selected release. With a previously downloaded copy, set `CCX` to its path and skip the download. Use `gh release download` with the same repository, tag and filename if the network requires authenticated access.

```sh
CCX="$(mktemp -d)/Field-Lab-Premiere-0.1.9.ccx"
curl --fail --location --retry 3 --output "$CCX" \
  'https://github.com/mattb/field-lab-deployed/releases/download/v0.1.0-alpha.19/Field-Lab-Premiere-0.1.9.ccx'
printf '%s  %s\n' 'c02b086fe17f009f6d9eb69b1fdfcfa3f79ad70fae0e5523782b0fcf469afa11' "$CCX" | shasum -a 256 -c - &&
  bash deploy/bootstrap.sh premiere --home "$APP_HOME" attach-ccx --candidate "$CANDIDATE" --ccx "$CCX"
```

Require both the matching checksum and successful payload verification before installation. A missing asset, mismatch or missing Adobe installer leaves the panel update pending. Continue independent Library checks. Never build a replacement package on the field laptop.

## Install at a quiet moment

After activating the matching application, have the editor save and quit Premiere normally. Keep it closed during installation. If the editor is working, defer this step. Never force-quit Premiere.

```sh
bash deploy/bootstrap.sh premiere --home "$APP_HOME" install --candidate "$CANDIDATE" --premiere-closed
```

Require the returned `state.current` to match the candidate, no pending attempt, and Adobe registration of the target version. A zero exit code alone is insufficient. After interruption or uncertain results run `reconcile` and inspect its response before considering any further installation. Preserve the previous package and ledger.

## Resume the paired project

If Premiere offers crash recovery, choose **Reopen** and review the recovered edits. The updated bridge automatically retries a snapshot blocked by the previous “paired project was replaced” message when a saved baseline exists. Keep the Library running and the panel open. Leave the existing pairing in place.

If Premiere reports a different project ID at the same path, the panel checks Field Lab ownership and matches clip IDs and source paths to the last saved snapshot. Automatic recovery requires all clips across at least two distinct paths, or at least 95% across five or more distinct paths. For a partial match, choose **Use this project** only if you recognize the recovered project. If the project is unrelated, open the original instead. Check for a new confirmed save before resuming duplicate cleanup.

1. Reopen the existing paired project. Choose **Window → UXP Plugins → Field Lab** and check automatic sync is on. Confirm the panel points to the intended ingest root and project. If access needs renewing, have the operator select that same folder. Do not create another project or reset the pairing.
2. Open **Field Lab Library** from the Desktop and expand the Premiere status at the upper right. Inspect the active project's local `/api/premiere/status` response. For a first pending operation with `operation_kind=snapshot`, `status=error` and the specific message `Requires locked access`, choose **Retry sync** once after the updated panel loads. Leave already queued work to run. Keep conflicts and other failed operations pending for diagnosis. Never cancel an operation or run duplicate cleanup during an update.
3. Check Premiere for populated bins and the Library for a confirmed save. Let the next newly created sync finish. A retry of an operation created before installation can repair the project but cannot verify the new runtime. If no new work is due, leave runtime verification pending until the next ordinary change. Do not edit footage metadata just to generate a receipt.
4. For a new operation created after installation, set `PROJECT` to the paired ingest root and `OPERATION` to the exact saved operation ID from its receipt. Run:

```sh
bash deploy/bootstrap.sh premiere --home "$APP_HOME" verify-runtime --candidate "$CANDIDATE" \
  --receipt "$PROJECT/_DIT_NOTES/editorial/bridge/receipt.json" --operation-id "$OPERATION"
```

Report registration, project save and runtime verification separately. Only claim runtime verification when this command confirms the current build and durable save. If the project stalls, choose **Export diagnostics** in the Library before restarting. Keep private installer and project records on the laptop.

For a known matching camera take, compare **Synced audio** in the refreshed Library with **Field Lab → Synced Takes** in Premiere after background checks finish. Look for one editable track per matching WAV and a disabled timecode clip when the channel is separate. A combined stereo clip stays enabled for editing. Use **Export diagnostics** if the files are present but the links are missing. Leave unmatched or unfinished footage intact.
