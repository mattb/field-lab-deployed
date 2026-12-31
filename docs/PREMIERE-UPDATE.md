# Update the existing Field Lab panel

Run this during the [normal update](UPDATE.md) on a laptop that already uses Field Lab with Premiere. Use the actual application home and the selected release checkout throughout. Keep the existing project, pairing, queue, edits and folder permissions. Skip this migration on laptops without the panel or a Premiere pairing. First-time setup has its own [installation procedure](PREMIERE-INSTALL.md).

## Prepare before going offline

Set `APP_HOME` to the managed application home found during discovery. Run the following commands in the pinned checkout. Read the JSON output after each command. Stop on a failure.

```sh
bash deploy/bootstrap.sh premiere --home "$APP_HOME" status
bash deploy/bootstrap.sh premiere --home "$APP_HOME" stage --version 0.1.22
```

Use the returned `candidate_id` as `CANDIDATE`. Inspect the Adobe registration with the returned UPIA executable and `--list all`. If an attempt is outstanding, run `bash deploy/bootstrap.sh premiere --home "$APP_HOME" reconcile` first. An unresolved attempt, unexpected registration, higher installed version, or different build at this version needs review. Leave the current installation intact. If the exact candidate is current and Adobe lists it as enabled, keep it installed. From alpha.34, finish this unchanged panel check here and return to the Library update. Preserve the last sync for diagnostics. Otherwise resume at verification.

Download the CCX from the selected release. With a previously downloaded copy, set `CCX` to its path and skip the download. Use `gh release download` with the same repository, tag and filename if the network requires authenticated access.

```sh
CCX="$(mktemp -d)/Field-Lab-Premiere-0.1.22.ccx"
curl --fail --location --retry 3 --output "$CCX" \
  'https://github.com/mattb/field-lab-deployed/releases/download/v0.1.0-alpha.35/Field-Lab-Premiere-0.1.22.ccx'
printf '%s  %s\n' 'b18748a37165d59f5d973ec59a102fcaa2cb5ff0ec8a7c7f909b7cf498a63056' "$CCX" | shasum -a 256 -c - &&
  bash deploy/bootstrap.sh premiere --home "$APP_HOME" attach-ccx --candidate "$CANDIDATE" --ccx "$CCX"
```

Require both the matching checksum and successful payload verification before installation. A missing asset, mismatch or missing Adobe installer leaves the panel update pending. Continue independent Library checks. Never build a replacement package on the field laptop.

## Install at a quiet moment

Have the editor save and quit Premiere normally before activating the matching application. Keep it closed during installation. If the editor is working, defer this step. Never force-quit Premiere.

```sh
bash deploy/bootstrap.sh premiere --home "$APP_HOME" install --candidate "$CANDIDATE" --premiere-closed
```

Require the returned `state.current` to match the candidate, no pending attempt, and Adobe registration of the target version. A zero exit code alone is insufficient. After interruption or uncertain results run `reconcile` and inspect its response before considering any further installation. Preserve the previous package and ledger.

## Resume the paired project

If Premiere offers crash recovery, choose **Reopen** and review the recovered edits. The updated bridge automatically retries a snapshot blocked by the previous “paired project was replaced” message when a saved baseline exists. Keep the Library running and the panel open. Leave the existing pairing in place.

A recovered project can have a new Premiere ID. At the paired path the panel checks Field Lab clips across the open project, including renamed bins and moved clips against the last confirmed save. Large projects can resume automatically when at least 50 distinct source paths match and those matches cover at least 75% of the saved masters. Smaller projects can resume with all masters matching across at least two paths, or at least 95% matching across five or more paths. Conflicting evidence in a small project may require the original project. If the panel offers **Use this project**, choose it only if you recognize the project.

Leave the paired project active while catching up. Switching to another project pauses delivery until you return. The first save puts new footage on disk. A later save includes annotations and synced takes. Search Bins can take longer to display their results. The panel reports skipped bin creation separately.

**Left unchanged** means Field Lab preserved those clips and continued with the others. Intentional edits can stay as they are. To look up a specific clip, choose **Details** in the panel or open the Premiere status at the top right of the Library and choose **Details**. After reconnecting missing footage, choose **Update Premiere** in the Library to check it again. New imports continue automatically. If every clip was left unchanged, Field Lab can still receive the next card. Check separately for saved imports and the latest confirmed revision. Keep the last confirmed revision when no annotations could be verified. Earlier requests blocked by Search Bin results, changed projects during sync or edited clips can retry automatically after the update.

1. Reopen the existing paired project. Choose **Window → UXP Plugins → Field Lab** and check automatic sync is on. Confirm the panel points to the intended ingest root and project. If access needs renewing, have the operator select that same folder. Do not create another project or reset the pairing.
2. Open **Field Lab Library** from the Desktop and expand the Premiere status at the upper right. Inspect the active project's local `/api/premiere/status` response. For a first pending operation with `operation_kind=snapshot`, `status=error` and the specific message `Requires locked access`, choose **Retry sync** once after the updated panel loads. Leave already queued work to run. Keep conflicts and other failed operations pending for diagnosis. Never cancel an operation or run duplicate cleanup during an update.
3. Check Premiere for populated bins and the Library for a confirmed save. Let the next newly created sync finish. A retry of an operation created before installation can repair the project but cannot verify the new runtime. If no new work is due, leave runtime verification pending until the next ordinary change. Do not edit footage metadata just to generate a receipt.
4. For a new operation created after installation, set `PROJECT` to the paired ingest root and `OPERATION` to the exact saved operation ID from its receipt. Run:

```sh
bash deploy/bootstrap.sh premiere --home "$APP_HOME" verify-runtime --candidate "$CANDIDATE" \
  --receipt "$PROJECT/_DIT_NOTES/editorial/bridge/receipt.json" --operation-id "$OPERATION"
```

Report registration, project save and runtime verification separately. Only claim runtime verification when this command confirms the current build and durable save. If the project stalls, choose **Export diagnostics** in the Library before restarting. Keep private installer and project records on the laptop.

If the Library has a named person, check **Field Lab → People** in the Project panel after sync and confirm their Search Bin contains a known clip.

For a known matching camera take, compare **Synced audio** in the refreshed Library with **Field Lab → Synced Takes** in Premiere after background checks finish. Look for one editable track per matching WAV and a disabled timecode clip when the channel is separate. A combined stereo clip stays enabled for editing. Use **Export diagnostics** if the files are present but the links are missing. Leave unmatched or unfinished footage intact.

If the last save had missing or extra Search Bin matches, let automatic sync run once. Keep the original pairing. For a previously incomplete sync, compare the saved revision with the last save before updating. Open **Details** for the People and Tags results in the new save. Confirm actual matches separately from clips updated for search only. Leave edited markers and transcripts intact. If matches are missing, choose **Export diagnostics** in the Library and report the counts, including search_repair if present. Do not repeatedly retry, recreate bins or change tags to trigger a sync.

When a previous save reported transcript read failures, allow the Library to queue the repair automatically. Open the existing project and **Window → UXP Plugins → Field Lab** with automatic sync on. After a fresh save, check **Details → Transcripts confirmed** and open a previously affected source clip in **Text → Transcript**. Preserve editorial corrections. If words are still missing, collect **Export diagnostics** from the Library. Do not reset the pairing or reindex the footage.
