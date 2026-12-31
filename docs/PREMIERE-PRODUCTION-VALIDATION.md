# Production transcript and plugin packaging trial

Development validation on Premiere Pro 26.2.2, 2026-11-12. No release was published. Personal footage, transcripts, names, annotation plans, project databases and native project files remain outside Git.

## Observed results

- A newly created native project imported 28 actual interview MP4s, totaling 17.06 hours. Original ingest folders were retained as native bins.
- The production adapter converted saved Parakeet subwords into 163,826 whole words with their recorded source times. All 28 transcripts passed native export/readback verification. Conversion took 3.80 seconds cold and 0.006 seconds with the conversion cache; ASR was not rerun.
- Existing global voice IDs remain separate from face names. Unnamed voices have neutral labels; ambiguous speech stays unassigned. English is an explicit fallback for saved transcripts without a language field, not a new language-detection result.
- Premiere's Text panel displayed a real source transcript. Selecting a word then checking the Source Monitor showed the recorded source time. A generated full-context preview also opened at an actual selected interview passage.
- Adobe's UPIA installed sealed CCX version 0.1.1, then updated it to 0.1.2 while Premiere was closed. Both versions produced fresh, durable native saved receipts matching their manifest versions and stamped runtime modules. The project folder permission and automatic sync setting survived the update.
- The maintainer's UDT 2.2.1 crashed when its packaging popup opened. The replacement packaging path invokes the unmodified, pinned Adobe SDK packaging class. It does not assemble an independent ZIP implementation or change Adobe security settings. See [installation instructions](PREMIERE-INSTALL.md).

The native save receipt is compact: transcript text is checked in the host, while the receipt retains verified counts, timings, speaker summaries and input/export hashes. A repeated acknowledgement may have a new transport receipt ID; deployment verification requires every other field to match the durable acknowledgement exactly.

## Editorial annotation example

Three full interview transcripts were analyzed locally with the installed 27B MLX model to prepare short whole-clip notes, shared topical tags and two exact spoken passages each. Quotes and source ranges are copied from saved transcript rows; the model supplies only editorial descriptions and row selections. Review narrowed one unsupported claim before application. These are AI suggestions used as a stand-in for operator annotation, not verified human notes or visual evidence. The plan is resumable; this example does not claim editorial annotation of all 28 interviews.

Generation for those three examples took 690.9 seconds for 9,744.6 seconds of footage (0.071x), excluding model loading. This is annotation-only timing, not a new ingest or complete indexing benchmark.

Application produced eight native topic Search Bins with verified source memberships, three whole-clip summaries and six timed source markers. A native selects sequence contains six linked A/V excerpts, totaling 289.68 seconds. Readback confirms all twelve audio/video track items retain their requested source In/Out and continuous timeline placement, including repeated excerpts from the same source. A subsequent saved metadata revision on plugin 0.1.2 reverified all 28 transcripts and 163,826 words.

The reviewed-plan importer writes notes, additive tags, full provenance, audit and replay receipts in one SQLite transaction. Exact replay is a no-op. Per-asset receipts allow a later extended plan without resurrecting tags changed by an editor. Changed evidence under an existing suggestion ID fails for explicit review. Simulated interruption rolls back notes, tags and receipts together. Notes use an explicit editorial-suggestion source and label; tag search evidence uses the neutral asset-tag source. The project-specific vocabulary and all generated plans remain outside the source checkout.

Final local checks: 463 Python tests passed, one skipped; the two synthetic media-generation tests also passed separately. All 36 viewer tests and the production build passed. The frozen plugin's 31 fake-host tests passed earlier; live host evidence is separate. Final SHA-256 checks matched all 28 original MP4s, and every pre-existing identity/observation/profile/annotation/link row remained unchanged. Nine AI suggestion rows were added. The derived catalog was republished with updated search metadata, so its file hash intentionally changed. The pre-update preview sequence GUID remains in the saved native project; this does not prove every possible editor object or modification.

## Boundaries

This is one existing development Mac, not a fresh laptop or an unplugged-network certification. Adobe installation/licensing and the ordinary UXP folder permission picker remain prerequisites. A locked Mac prevents further interactive inspection but does not imply that the saved project or local journal failed. Source-media hashes, existing metadata preservation, native tag-bin memberships and annotation receipts are recorded in the local trial evidence, separately from automated tests.

The local service used the development checkout and a separately identified validation runtime. That is not evidence that a production application release was installed. The CCX installation/update tests are actual Adobe installer and host tests. OffShoot and CCC configuration was not changed.

## Premiere 27.0.0 Search Bins

Local trial, 2026-12-30. Use an isolated project and the installed Adobe panel. Generate 1,000 distinct numbered four-second H.264 clips across ten days and forty cards, with 100 timed notes and 250 synthetic transcript packets. Start with 118 tag assignments. Close and reopen the project, then expand to 40 tags in three groups and 20 people. For clip index i from 0 to 999, set j = (73i + offset) mod 1000. Assign tags j mod 40 for j < 385 and (j + 17) mod 40 for j < 200. Assign people j mod 20 for j < 146 and (j + 7) mod 20 for j < 40. Each advance of 17 removes the last tag from 17 clips and the last person from 17 others.

| Save | Action | Tags matched | People matched | Extra Tags / People |
| --- | --- | ---: | ---: | ---: |
| 1 | Released panel, initial import | 118/118 | 0/0 | 0 / 0 |
| 2 | Reopen, offset 0 | 585/585 | 186/186 | 0 / 0 |
| 3 | Restart Premiere with offset 17 queued | 568/585 | 186/186 | 34 / 17 |
| 4 | Install candidate, queue unchanged Library snapshot automatically, reopen | 585/585 | 186/186 | 0 / 0 |
| 5 | Reopen, offset 34 | 585/585 | 186/186 | 0 / 0 |
| 6 | Restart Premiere, add one timed note only | 585/585 | 186/186 | 0 / 0 |
| 7 | Restart Premiere with offset 51 queued | 585/585 | 186/186 | 0 / 0 |

The released panel reported both membership and annotation write failures for precisely the 34 clips losing their last assignment. Revision 4 used the ordinary Library snapshot queue without requesting a manual retry. For revisions 4–7 the installed candidate reported the same 60 native Search Bin identities as revision 2, 1,000 distinct masters, no unavailable memberships, 250 verified test transcripts and the expected timed notes. The panel checked returned project item IDs against each expected bin after the save. The test driver used the real Library database and bridge directly and supplied synthetic metadata. It did not test camera decoding, transcription quality or ingest.

The live trial reproduced failed field clears. It did not reproduce the field project's exact counts. A separate automated test models an index returning only 118 of 585 tag assignments and zero of 186 people assignments despite correct metadata. It assumes Premiere indexes a fresh notification. Verify actual post-save memberships in Export diagnostics on the original project before claiming that case resolved. The transcript read failures on that project remain a separate question.

## Premiere 27.0.0 late transcript delivery

In a disposable 1,000-clip project with 250 existing transcripts, 156 more transcripts arrived after their clips. Panel 0.1.21 reported 156 transcript read failures. After installing packaged 0.1.22 through Adobe, the journal worker requested a repair automatically. Revision 13 imported 156 and confirmed 406 transcripts with zero skips. Premiere matched 585 of 585 tag memberships and 186 of 186 People memberships.

After a manual correction in Premiere, save, close, reopen and a Library note change, revision 15 confirmed 405 transcripts, preserved one edit and imported none. The native Text panel showed the corrected words. Both Search Bin counts held. These are local synthetic media results. The field project and older hosts without a reliable transcript presence check require separate verification.

## Premiere 27.0.0 saved searches and recovery, alpha.36

The installed 0.1.23 CCX ran twelve syncs on an isolated copy of an edited field project. The field drive was absent. Two online control clips alternated a Tag and a Person, including an unchanged repeat. A test driver supplied requests to the production panel. Independent inspection of each saved file found the correct control members, all 1,335 original clip IDs and the same 92 original queries with no missing or extra results. A manually added bin survived reopening and a full application restart.

A separate copy began with 141/910 Tag and 0/238 People memberships. The Library monitor used reconstructed ownership because the original journal was unavailable. The test invoked its repair request directly, quit Premiere without saving the temporary offline state, verified the backup byte for byte and reopened the same copy. Saving on the monitor's cue restored 910/910 and 238/238. A full quit, reopen and save held those results. These totals include repeated queries. The managed subset counted each identity once.

Both copies retained 167 sequence names and IDs, 2,402 tracks and 2,061 timeline placements including their source references and trims. This comparison doesn't cover effect parameters or online playback of the absent originals. The local trial exercised a newly generated cache with a stale saved project. The earlier field experiment used the affected laptop's actual stale cache.

A separate 1,000-clip synthetic paired project used the normal project store, snapshot queue and installed panel. Adding one existing tag yielded 586/586 Tag memberships. Removing it restored 585/585. People stayed at 186/186. Saved-file checks matched both receipts, with zero missing, unexpected or unavailable results. Both operations passed the deployment runtime verifier against the project journal.
