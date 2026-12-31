# Building Field Lab inside Premiere

**The editor owns the project.** Field Lab can add a take, describe a source and help someone find a moment. Once a person starts cutting, the arrangement on screen is evidence of what they want to keep. A good second sync brings in new work and leaves yesterday’s cut recognizable.

This is a developer guide through alpha.34, panel 0.1.22. [Part I](#part-i--working-rules) gives the rules for a new feature. [Part II](#part-ii--cases-from-the-shoot-and-the-test-room) shows where they came from, including designs we abandoned. For an actual installation use [first pairing](PREMIERE-INSTALL.md) or [update](PREMIERE-UPDATE.md).

## Part I — Working rules

### If you’re thinking this… it’s probably really this

Start with the right-hand check. These are competing explanations, not automatic diagnoses. Case letters refer to Part II.

| If you’re thinking… | It’s often really… | What would settle it? |
|---|---|---|
| “No queued changes. Everything arrived.” | The Library failed before publishing a request. | Compare the last edit, preparation error, operation and save time. **A** |
| “The editor needs to pair again.” | The right project is open but a host call failed, or a request is waiting. | Locate the last successful step before touching pairing. **A, B** |
| “A new GUID means someone replaced the project.” | Recovery or a runtime identity difference is possible. | Compare the live path and managed inventory. Inspect the full scan. **B** |
| “637 of 789 means 152 clips are wrong.” | An early exit counted a matching prefix. | Change just the media path at item 638 in the old fixture. **B** |
| “I can see the import. It’s saved.” | Items exist only in memory. | Reopen with automatic sync paused. **C** |
| “A save succeeded, so every bin is correct.” | Premiere saved the masters but search still returns old results. | Compare actual member IDs, including extras. **D** |
| “We just need a longer sleep.” | A metadata clear may have failed permanently. | Read the field before testing index lag. **D** |
| “An empty People bin means face recognition failed.” | A confirmed Library assignment may have stopped anywhere before native search. | Trace one manually named person to a returned item. **A, D** |
| “Fixing transcripts will fix search.” | The two can fail independently. | Compare bin membership with word delivery on the same clips. **D, E** |
| “Transcript export threw. We should rerun speech recognition.” | The Library may already have words for a previously empty Premiere clip. | Check the Library, prior ownership and native presence separately. **E** |
| “No dialogue found. Force a reimport.” | A stale Text panel can hide valid words. | Check the selected source ID, export and word seek. **E** |
| “Six seconds of selects means the edit is right.” | The sequence can contain six seconds from the wrong source ranges. | Read both clocks on audio and video. **F** |
| “Four mics matched, so they’re in sync.” | Their clocks may share the wrong offset. | Compare audible transients at several positions. **G** |
| “That track looks silent. Reuse it.” | It may be quiet camera audio. | Establish routing and preserve ambiguous tracks. **G** |
| “A deleted file means delete its Premiere item too.” | Several items may hold different edits of the same recording. | Follow each item to the survivor and inspect the cut. **H** |
| “The plugin caused the crash.” | A crash report may only tell us which script was active. | Separate native import, panel load and the last mutation. **I** |
| “CI passed, so the field laptop is covered.” | The installer, loaded code, host version or project history can differ. | Verify the shipped download, fresh runtime receipt and recipient outcome. **D, I** |

### 1. Give each operation a clear owner and an observable finish

| The editor wants to… | Field Lab should… | Check in Premiere |
|---|---|---|
| Find all footage of someone | Project confirmed associations onto existing masters. Keep face, speaker and manual evidence distinct from a name mentioned in speech. | Open **Field Lab → People → name** and inspect the returned clips. |
| Organize footage | Put stable tag identities in project metadata. Organize managed Search Bins by group. | The same master appears in each relevant bin and disappears from the old one after a change. |
| Describe a shot | Put whole-clip notes in project fields and timed notes on the source. Distinguish suggestions from operator notes. | A marker follows its source moment. An editor’s sequence marker stays in the cut. |
| Read or correct dialogue | Deliver timed words to the native source transcript. Respect corrections. | Open the source in **Text → Transcript**, click a word and check where it lands. |
| Preview a result | Navigate to that source and moment. Keep it separate from assembling selects. | On a host with Source Monitor seek, the timeline and unsaved work stay untouched. |
| Cut a take | Supply an editable sequence with independent sound tracks. | The editor can solo a mic, trim a shot and get the next card without losing that work. |

The Library owns its saved annotations and analysis. Premiere owns its project, native edits and save operation. Field Lab tracks the last values it delivered. Compare those with **both** the current project and the next Library values. Change only the parts Field Lab still owns. Preserve unfamiliar or edited values and continue independent work. Preserving a Premiere correction does not imply that it was copied back to the Library.

Keep verified originals intact. Use Premiere project metadata through UXP, even when the payload is XMP. On the test machine, check preferences for writing XMP IDs on import, writing clip markers to XMP and linking clip and XMP metadata. Inspect originals and sidecars after a representative round trip. Never use a rewritten project XML file or a media metadata rewrite as a shortcut to a native edit.

### 2. Build for two applications that come and go independently

Follow one operation across these boundaries when debugging.

1. [The Library and journal](../ditnotes/premiere_bridge.py) prepare eligible assets and persist the desired change. Media can arrive before analysis. Keep durations, notes, words and mic matches independently recoverable. A preflight failure can happen before a new revision exists.
2. [The panel](../premiere-plugin/main.js) needs permission to the Field Lab project root containing `_DIT_NOTES`. The normal local exchange lives under `_DIT_NOTES/editorial/bridge`. The Library publishes a request, the panel reports activity and returns a receipt, and the Library reconciles it. Keep the durable queue usable while Premiere is closed. Polling an idle bridge should leave the native project alone.
3. [The native adapter](../premiere-plugin/native.js) identifies the active project, inventories existing items, applies changes and reads the results back. Save imported media before optional enrichment can hold it up. **Saving the project can also save the editor’s unfinished work.** Source Monitor seek avoids a save. When that capability is unavailable or disabled, the older preview path creates and saves a full-context sequence. Account for this side effect.
4. The journal checks the result against the operation that requested it. Keep the last confirmed save visible while newer work waits. Separate applied, saved and verified. A saved revision can still have incomplete search results. A Source Monitor navigation receipt can say `saved` even though no project save was needed.

After a crash, cancellation or lost reply, inspect what survived before trying again. Use the operation, prior receipt, managed item IDs and sequence checkpoints. Resume only the unfinished part. Cancellation does not roll back native edits. Opening a different project should leave the request waiting for the paired one. Recheck the active project after yielding, especially before a write or save.

### 3. Work with the host’s actual object model

- Read and await host data outside the critical section. Cast the item to the type the API expects. For action-based changes, follow `transact` in [native.js](../premiere-plugin/native.js). Enter `project.lockedAccess`, call `executeTransaction` synchronously and construct lock-dependent actions inside its callback. Check rejection and read back the result. Never await or yield inside the lock.
- Use small batches. Yield between completed operations, publish the current phase and stop stale work when the editor switches context. A single rejected import should not put a codec dialog in front of every later tag change.
- Treat the bridge folder, active project path, runtime GUID and managed project contents as different evidence. A path can be reused and a runtime ID can change. When a snapshot’s GUID differs beyond formatting, evaluate continuity across the whole inventory. If the target really is uncertain, wait or ask once about that project. Commands accept formatting differences but cannot infer continuity this way. Explicit relink requests require the exact GUID. See `checkIdentity` before reusing a recovery rule.
- Distinguish a recording, a file on disk, a Project panel item and each use of that item on a timeline. Two items can legitimately reference one file. A Search Bin result is another view of an item. Track managed IDs even when the editor moves or renames the bin. Leave manual imports alone. Remember deliberate removals across later syncs. Offline media can return.

### 4. Treat the timeline as a human document

[The sequence adapter](../premiere-plugin/commands.js) handles navigation, selects and synced takes. Keep the source master’s In/Out intact. For each timeline item record its source In/Out, timeline start/end, source identity, track and enabled state. Set the source range on the instance, read the resulting position, then move by the remaining difference. Check picture **and** sound.

For normal forward playback, sequence time minus source time must match the intended offset at both ends. Two equal offsets can still put an entire mic out of sync. Compute it per cut. Do not extend this assumption to retiming, reversals or layered compositions. Use the host’s ticks and actual rate. Choose tolerances for the operation. A rounding allowance for an inserted WAV can erase a deliberate one-frame marker adjustment if used for ownership.

Keep every camera channel. Disable only an item known to carry isolated audio timecode. Leave combined stereo and ambiguous mappings enabled. Place external mics beyond the camera tracks. On a new take, enable usable camera sound and all external mics together.

On a later sync, look for the existing sequence and its manifest even outside the generated bin. Add missing microphones on new tracks only where the current cuts and previous timing still support it. Preserve existing tracks, mutes, names and mix. If the alignment itself changed, keep the old cut and offer a clearly named **Corrected** take. Never rebuild an edited sequence in place to make the manifest agree. Respect intentional deletion. Do not silently restore a deleted take.

### 5. Verify the result the editor uses

For metadata, check the registered field and returned value, then query the actual Search Bin. Compare expected and observed **item IDs per bin** in both directions. Count missing, unexpected and unavailable results separately. Equal totals can hide exchanged clips. Allow bounded settling and refresh affected, still-owned fields when appropriate. Save imported media early. For the final save, let changed queries settle first. Check the saved project independently of the panel, including after reopening.

For transcripts, distinguish a clip that never had words, an editor-owned transcript, a previous confirmed import now missing, and a read that failed. Use `hasTranscript` where available. An export exception on an existing clip alone gives no permission to overwrite it. Verify imported words and timing by native export. Retain compact evidence rather than copying an entire interview into every receipt. Keep notes, search and other clips moving if words must wait.

### 6. Let the editor keep working

Start with the outcome of the last action. A local save can finish while delivery waits. A manual **Update Premiere** needs immediate feedback, including when nothing changed. Put routine exceptions under **Details**. Ask for action only when it changes what happens next. After the Library confirms the note save, if the panel is closed, say “Your note is saved. Open the paired project and choose Window → UXP Plugins → Field Lab to sync it.” If sync is already running, let it finish.

For engineering, capture the host version, actual loaded module builds, operation and revision, last completed phase, first failed step, useful counts and bounded examples. Keep private paths, notes and dialogue out of shareable logs. Use **Export diagnostics** before resetting anything. Avoid making the editor inspect hundreds of exceptions, change tags to trigger sync or pair again to clear an error.

### 7. Test the second sync and the next morning

Use the installed panel on the editor’s Premiere build. A local development package can differ in installer version when Adobe requires it. Compare the runtime files, account for the manifest difference and verify loaded module IDs on a fresh operation. A mock can test a decision. A substitute panel cannot establish that Adobe loaded the shipped one. Follow the [release checks](../AGENTS.md#premiere-installer-release-procedure) for publication.

For a consequential change, use a disposable project. Make an edit, deliver a second card or correction, interrupt one handoff, then close and reopen **with sync paused** so replay cannot conceal a failed save. Inspect the project before resuming. Resume and repeat an unchanged sync. Compare the cut, master count, bin contents and editor changes. Pick the cases below that exercise the change. Keep fault injection out of working projects.

## Part II — Cases from the shoot and the test room

**Field** describes what the operator or diagnostics actually showed. **Trial** describes what we reproduced. A matching symptom does not establish the cause on the original laptop.

### What the field disproved

| What we thought we had proved | What happened after deployment | Add this to the next test |
|---|---|---|
| The panel polls successfully, so import works. | An empty project stayed empty. The first write needed locked access. | Start with no bins and verify the first master after reopening. |
| Giving the editor a People column makes people findable. | The editor still asked how to find people. Later, even the new People bins failed to appear. | Start with an existing name, upgrade without renaming anyone and find a known clip through the Project panel. |
| More forgiving project recognition will recover the queued save. | The scan stopped before the recovery rule could run. | Relink a single item partway through a large project. Check the rest and the next ingest. |
| The 216-clip recovery test cleared the problem. | A fresh field save still returned zero People matches. | Read the recipient’s host build first. Exercise an upgraded project across restarts and verify membership. |
| Search survived transcript errors, so late dialogue was covered. | The field reported 156 read failures. Our test never required delivery. | First import without words. Add them later and seek from the native text. |
| A clean four-mic recording tested both clocks. | The editor found that turning on the tone could make matches disappear. | Vary clock agreement and damage one section of tone. Measure alignment independently. |
| Testing all selections proved deletion was usable. | Pausing Premiere blocked cleanup. Later a busy indexer produced a similar loop. | Test the ordinary selection with sync paused and a card processing. Inspect the retained and removed paths. |
| A verified installer means the update instructions work. | A stale published checksum asked the editor to decide which build to trust. | Follow the published guide against the actual download. Fail the release check before asking an editor to update. |

### A. The same empty panel had three different explanations

**Field.** In one early report, two clips appeared as `00:00`, the Library said “Asset duration is not ready” and Premiere said “No queued changes.” No request had reached the panel. Later, with 738 assets ready, we again suspected a bad timestamp. The actual error was **Requires locked access** during the first bin creation. A separate database-open error appeared at the same time. Treating those as one failure would have sent us to the wrong layer.

**Field.** After People bins shipped, we expected existing names to populate automatically. The editor asked where to find them. **Update Premiere** appeared to do nothing. Requested and saved revisions both read 3, but the last save was old. This time the Library really had stopped while preparing source times. The panel was accurately describing a previous success.

**Trial and change.** A transcript ending at 10.15 seconds on a 10-second clip reproduced the blockage. Bound the exported span to the source, keep the Library record intact and isolate a bad item. Check that the next revision actually arrives, a known person is findable and an existing cut survives. [Alpha.26](RELEASE-v0.1.0-alpha.26.md) also made the button report progress. A successful status request proves only that the status service answered.

### B. Crash recovery exposed a counting bug

**Field.** The path and the saved project’s root identifier agreed with the previous save. Premiere showed a recovery notice and Field Lab declared the project replaced. The original error omitted the observed runtime ID. After adding diagnostics, the next report showed a different live ID and 637 matches out of 789. An engineer could easily have asked the editor to relink 152 clips.

**Trial.** The old scan stopped at the first disagreement. Changing only item 638 could give the same result as relinking the entire remaining group. Even 788 matches could fail before the intended recovery decision ran. A separate hard kill of a disposable 26.2.2 project retained the saved GUID and did not restore the unsaved bin. We exercised a different expected GUID separately. The kill did **not** prove that a crash changes the GUID.

**Related trial.** An editor moved all of one card into a working bin. The next card stalled because the old code mistook a changed hierarchy for a project-wide conflict. Exercise a whole-bin move, a child rename, a deliberate removal and another import in succession. Confirm the new card arrives without recreating the old arrangement. A display name alone cannot grant ownership of a replacement bin.

**Practice.** Record both IDs and why each item was held. Separate project recognition from per-item ownership. Finish the scan before interpreting counts. Resume safe work when the paired project returns. Preserve a human relink. If unrelated footage replaces the bytes at an identical path, path equality alone cannot detect that substitution. We reproduced that risk and did not add a full-shoot hashing pass. [Recovery tests](../tests/test_premiere_recovery.py)

### C. The editor saw the new shots, then lost them on reopen

**Trial.** Search Bin membership was once a prerequisite for saving. Twice, Premiere displayed the new footage while the index was behind. The save never happened. On reopen the shots were gone. The fix was to save imports first. The field results in D explain why we still have to check search afterward.

The opposite interruption matters too. In the [native trial](PREMIERE-NATIVE-VALIDATION.md), Premiere saved revision 9 while the stopped service still recorded 8. Reconciliation recovered 9 without creating another sequence. Try both interruptions. For the second one, a perfect looking project can still acquire duplicate sequences on the next launch.

### D. Our strongest local green result missed the field failure

We initially treated a successful metadata write as evidence that the editor could find a clip. Then we tested real bins, but on a different host and a simpler project history.

| Evidence | Tags | People | What it established |
|---|---:|---:|---|
| Local 25.6.6, 220 clips after reopen | 440/440 | 217/217 | All 216 deliberately affected clips recovered in this trial. |
| Field 27.0.0, alpha.28, saved revision 4 | 121/347 | 0/66 | The update and save worked. The matches still failed. |
| Field revisions 25 and 26, through alpha.32 | 118/585 | 0/186 | Fewer transcript errors and another save brought no gain in matches. |
| Local 27.0.0, 1,000 clips, queued reassignment at restart | 568/585 | 186/186 | There were also 34 extra tag memberships and 17 extra People memberships. Even 186/186 was wrong. |
| Same local project after repair and repeated reopens | 585/585 | 186/186 | Zero extras and the same 60 managed Search Bin identities. |

These are **memberships**, not distinct clips. The older “264 clips to check” grouped 216 metadata issues, 43 path differences and five protected edits. It could not tell an editor who was missing. The host difference exposed a test gap. It did not explain the entire field result.

**Trial and change.** In 27.0.0, clearing a populated project text field with an empty string failed when 34 clips lost their last assignment. In `metaAction` we use a zero-width space (U+200B) only to clear a populated field and read it back as empty. A missing field in an older request can mean “leave alone.” An explicit empty list means “remove the assignments.” Preserve that distinction. For an isolated miss, try one targeted refresh and check membership again. More waiting cannot repair a rejected write.

**Field repair and save order.** Updating 133 clips left all People searches empty. On the field machine a fresh project-specific Adobe metadata cache restored 910 Tag and 238 People memberships across 92 existing bins. That experiment restored the old state afterward. In a separate reassignment trial, the live panel saw the new clip on five saves while all five files on disk retained the previous member. Distinguish late indexing during save from an already stale cache. Check each saved bin against its own members, including assignments that went to zero. Avoid mass metadata rewrites. Only prepare a rebuild at the editor’s request, after a normal quit, from the latest project and with a backup. Cache naming and project XML are observations from Premiere 27. Revalidate them on new versions.

**Earlier ownership trial.** In 25.6.6 the editor moved Portrait and renamed it Hero shots. Deleting the tag preserved the bin, but it still showed two results immediately afterward. Ownership and refresh need separate assertions. The host reported the same type for ordinary and Search Bins. A same-name replacement can fool legacy receipts that lack bin IDs. In a [separate merge and undo trial](PREMIERE-NATIVE-VALIDATION.md#spelling-corrections-in-premiere-2566), two people with identical spelling retained separate memberships after one was renamed.

Test “Sea ice” against “Sea ice cream,” a person and tag with the same name, renaming a group, moving a managed bin, removing the final assignment and a note-only save. The [live trial](PREMIERE-PRODUCTION-VALIDATION.md#premiere-2700-search-bins) reproduced the clear failure. The exact field counts were simulated separately. Neither result establishes that the original field project recovered.

### E. The passing transcript test that missed 156 failures

**Field.** Revision 26 reported 156 transcript read failures. Our earlier test proved search still worked when transcript reading failed. It had no assertion that the words ever arrived.

**Trial.** On Premiere 27, 250 transcripts supplied at import worked. We supplied 156 more after the clips were already in Premiere. All 156 failed on the older panel. Exporting an absent transcript could throw. Field Lab treated the exception as a reason to abandon the import. In the [installed panel trial](PREMIERE-PRODUCTION-VALIDATION.md#premiere-2700-late-transcript-delivery), the new presence check and automatic catch-up imported all 156. After a manual word correction, reopening and adding a note, we confirmed 405 transcripts, preserved one correction and imported zero again. This was the desirable result.

Two useful controls came from earlier work. On 26.2.2 a valid native export coexisted with “No dialogue found.” Closing only the Text panel and reopening **Window → Text** restored the view. Clicking a word sought to `00:00:03:06`. On 28 real interviews, 163,826 timed words exposed the cost of copying full transcript data into receipts. Inspect the actual source and keep compact verification results. A source word seek does not prove project-wide search.

### F. A believable timeline can contain the wrong frames

**Trial.** An early selects sequence had the right duration and wrong source offsets. The [six-second regression case](PREMIERE-NATIVE-VALIDATION.md) uses Morgan source 1–4 seconds at timeline 0–3, then Casey source 2–5 at timeline 3–6. Check both streams and the untouched master ranges after retagging and reopening. In a separate marker test, the editor moved a source marker from 1.000 to 1.041667 seconds. A later Library note change silently put it back at 1.000. A 50 ms comparison tolerance had swallowed a whole frame at 24 fps. See `markerEqual` for the tighter comparison now used.

**Preview is a different operation.** On 26.2.2, preview used a sequence. On 27, opening a source could complete before seeking worked, and the seek return value could disagree with the playhead. Verify the active item and position, account for nonzero media start, retry briefly while loading and stop if the editor changes sources. Check the active cut and project save time did not change. [Source preview tests](../premiere-plugin/tests/source-preview.test.cjs)

### G. “Modem noise,” a late fourth mic and an edited take

**Field.** The editor reported better grouping without the audio timecode tone.

**Local control.** On the clean Ninja recording, all four DJI WAVs aligned with or without the tone. Removing it left an embedded clock that happened to agree. That first test missed both defects.

**Trial.** Corrupting five seconds of tone made the old matcher reject four valid WAVs. Removing the tone and shifting the embedded clock by five seconds gave four matches almost five seconds wrong. Use recording-day candidates across cards, check overlapping clocks against shared sound, and preserve manual choices. Correct when independent waveform measurements agree. Inconclusive sound can remain a possible match. Those tests explain how the symptom can happen. We have not confirmed the cause on the affected field recordings.

**Timeline.** Earlier layouts consumed quiet camera tracks or silenced the whole camera. The test recording had ten channels. Keeping A1–A10 and adding four mics on A11–A14 preserved the camera sound. Those numbers belong to this fixture. Infer the actual layout each time. Setting a WAV’s source In moved its timeline position, and the untrimmed end could round to a sequence frame. Check the intended offset at both ends and listen to the clap and speech.

Deliver three mics, trim the take, mute a track, then deliver the fourth. Verify the same compatible edit gains a track. Change an existing offset and verify a [Corrected sibling](RELEASE-v0.1.0-alpha.31.md) instead. The original keeps its old timing and mix. A referenced WAV on a second drive can go offline. Tests using two folders on one Mac do not establish physical reconnect behavior.

### H. Making Premiere a condition of deletion blocked the shoot

**Field.** We had tested selections, but a paused sync left the delete button inert. The proposed instruction to resume Premiere solved the developer’s dependency by giving the editor another job. Later, a different delete → refresh loop looked similar. We reproduced that one under an indexing lock. The recording alone could not identify which lock the laptop held.

**Current route.** [Selected duplicate cleanup](RELEASE-v0.1.0-alpha.22.md) verifies the selected files against retained originals and records where they went. It can run [with Premiere closed](RELEASE-v0.1.0-alpha.20.md). Temporary **Media Offline** is recoverable. During ordinary sync, `reconnect` follows redirects for managed items and respects a different user-selected link. Other projects and manual references may need **Link Media**. The separate explicit `relink` operation’s checks are not prerequisites for ordinary deletion.

**Two trials.** In the older relink-before-delete workflow, a three-second edit using the later copy retained its sequence identity and source and timeline ranges after a note, a tag and a reopen. In the later offline cleanup trial, we disconnected the bridge, deleted a duplicate and reconnected. Both existing items pointed to the survivor after save. That trial used Adobe’s command interface and did not exercise panel attachment. Recheck later annotation delivery too. Never collapse those two items just because they now share a path.

### I. Separate Adobe, the installed panel and the underlying media

- **Packaging.** Mocks passed. The first live sync created a bin and then hit an Adobe API type error. Reloading a development panel could leave stale modules. On alpha.24, two installer downloads agreed with GitHub while the guide still listed an older digest. Verify the downloaded artifact against tagged source and the guide. Confirm a new operation reports the expected loaded modules. A successful installer alone establishes none of the editorial results above.
- **Codecs.** A real HEVC clip failed through the panel and through Premiere’s own import. A signature warning inside the sandbox was misleading. Creative Cloud installed components after Premiere started. Restarting restored native import. Undoing the manual import let us test Field Lab independently. This did not establish offline codec readiness. Use the original file as the control.
- **Crashes.** A field crash report named an active bridge script. A local crash attaching a panel was a different observation. Neither isolated a specific failing call. Capture the last phase, reproduce with the same entry point and distinguish a panel load from a command-only test.
- **Storage.** We retired automatic stitched 360 editing copies after field feedback. Use matching LRF media for Library preview and analysis. Leave OSV originals out of automatic Premiere delivery and preserve existing edits. The [editorial SSD proxy plan](EDITORIAL-SSD-PROXY-PLAN.md) describes future work. Rendering, attaching and successfully switching back to originals are three separate results.
