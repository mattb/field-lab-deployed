# First field-laptop smoke test

Use your own short video with speech, a visible person and two visibly different moments. Make a disposable copy in a new test project outside real ingests. Do not use licensed demo media or import another person's labels. Record actual commands, duration, platform and outcomes in a local report; exclude that report's media paths and identity data from Git.

1. Check the installed release and `prepare-offline --check` with its own interpreter. Both Qwen model roles, the other required models, search assets, built UI and native app must be present. Check `analysis_models` and `chat_models` separately; overall readiness must include the 27B chat model. A merely downloaded model is insufficient if the runtime cannot load it.
2. Process the test clip with the installed `dit_notes.py process INPUT --project PROJECT` command. Serve that project on an unused local port, then open its browser UI. Check playback, complete timestamped transcript, concise visual notes and local search. Sparse stills may miss appearances; do not treat a no-match as proof of absence.
3. Save a distinct test note and, if detected, a face/voice name through the UI. Stop and restart the service, reopen the same project and confirm those exact edits persist. Do not copy these labels into a real project.
4. Start processing a second disposable clip, interrupt the AI process cleanly, then restart/reconcile. Confirm work completes without duplicate records or lost edits. A separate SIGKILL disaster test belongs in a temporary test home; never kill a real OffShoot transfer.
5. Disable internet access after preparation. Repeat local readiness and a short own-media process/search/chat request. Record what was actually exercised, and restore connectivity if desired. Do not change system network settings without the operator's direction.
6. Run `bash deploy/bootstrap.sh verify-offshoot` to read back the configured preferences/preset/hooks. Then attach a test card and transfer a small set through OffShoot. Confirm its selected destination, complete-card hierarchy, verification mode and counter before starting. Confirm OffShoot reports a successful source-and-destination verification and writes a supported successful transfer receipt. Confirm the AI queue has one corresponding job, the job completes and its footage opens in the library. Check originals have not been renamed or modified.
7. Restart once more and confirm that completed work is reused and the queue reconciles. Test a duplicate receipt in the isolated automated test harness, not by editing a real receipt.
8. Confirm no CCC task was changed. Retain the source card. Verify a second independent copy and play/check footage before authorizing card reuse.

Keep separate results for software tests, local model inference, UI persistence, offline use and the physical OffShoot transfer. If the ingest drive or test card is unavailable, report those checks as deferred; the install is not a validated field ingest until they pass.

If using a MacDroid/MTP camera source, also run the [adapter acceptance checks](MACDROID-INGEST.md#acceptance-before-field-use), including an uncached interrupted download and receipt/queue verification. A card-reader test does not validate this path, and a source reread through MacDroid may use its cache.

For requested date-filter backup rotation, follow [rotation acceptance](BACKUP-ROTATION.md#acceptance). Use disposable local folders to test proposals and handover recovery, then supported CCC UI to confirm actual task endpoints, date inclusions/exclusions, late footage, capacity and copy/restore verification. Planning tests do not prove CCC configuration or physical backup success. Preserve existing tasks and data.

## Failure scenarios

The automated deployment suite must exercise: interrupted staging, partial/tampered download, archive path escape, missing offline files, failed preparation, concurrent update attempts, source/config symlink hazards, activation failure, rollback and preservation of existing `current`, shared data and project metadata. Run in temporary directories. A passing suite does not imply a power-loss test on the destination filesystem.

If installation fails before activation, the previous release must remain current. If the Mac loses power around activation, inspect the current/previous pointers and readiness before restarting. Do not guess a release path, delete lock files to bypass a live update, discard a queue or overwrite a metadata database.

Test overlapping background indexing in a disposable project: while an ingest is running, save an operator note that requests an index refresh. The status endpoint must remain reachable. A brief project-lock collision should show "Waiting for project" and recover automatically; a longer collision must leave the job pending for another attempt. If analysis was already sealed before publication became busy, the retry must reuse it. Stop during a wait and restart; the queued work must resume without deleting a lock file or resetting the project. The automated Controller tests exercise these paths with real file locks and an HTTP status server; repeat the ordinary concurrent-edit case on the recipient laptop before field use.

## Library regression checks for developers

Use a development checkout with the application Python environment, FFmpeg, Node, Playwright and Chrome. These checks generate temporary data or intercept requests. They do not need a shoot drive or production credentials. Build the viewer after changing it so Chrome tests the same version as the server.

```sh
(cd viewer && npm test && npm run build && node tests/tag-navigation.cjs dist && node tests/untagged.cjs dist)
python development/people_stress.py
python development/library_stress.py
node --test premiere-plugin/tests/*.test.cjs
```

The People test uses 5,000 clips and simulated face and voice observations. Check the time to the **correct person** while changing clips, recovery after a server restart and the saved name in the database. The Library test covers navigation, drafts, lost save responses and duplicate cleanup. Neither measures model inference. For native tag changes, repeat the [Premiere 25.6.6 trial](PREMIERE-NATIVE-VALIDATION.md#library-groups-and-tag-edits-in-premiere-2566) on disposable projects.
