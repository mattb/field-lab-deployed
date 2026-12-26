# Rotate CCC backup disks with date filters

CCC reads the original ingest project directly and performs every backup copy. The ThunderBlade's date/card folders stay where they are. Rotation uses one permanent dedicated CCC task per physical backup disk, plus a private assignment ledger. No cutoff dates need to be guessed before the shoot.

## Short requests for Codex

Connect the ingest drive, current backup and next dedicated backup disk. Finish active transfers. Choose one request. The same words work for every rotation. If the guide is not installed locally, use the repository link below.

- **Prepare ahead** — “Use Field Lab’s backup rotation guide to prepare my next backup disk. Keep the current disk active.”
- **Switch now** — “Use Field Lab’s backup rotation guide to switch to my next backup disk.”
- **After using the next disk offline** — “Use Field Lab’s backup rotation guide to finish my offline backup switch.”

For a standalone request, append “Follow https://github.com/mattb/field-lab-deployed/blob/main/docs/BACKUP-ROTATION.md”. No drive names, dates, task IDs, prior conversation or software update request are needed.

### Instructions for Codex

Read the [backup skill](../.agents/skills/field-lab-backup/SKILL.md) and [private records procedure](BACKUP-ADOPTION.md#3-establish-the-first-current-set-or-reconcile-prior-sets) before making changes. Use the installed release's commands and actual application home. A backup request leaves the primary, OffShoot, software version, unrelated CCC tasks and existing deletion policies alone. Never run primary cutover for a backup disk change. Use the supported CCC interface. If app control is unavailable, give only the remaining on-screen steps.

1. Discover the active primary, original project root, current task, Desktop binding, disk identities, available space, previous assignments and latest CCC Task History. With a shoot registry, use [this primary's ledger and sets](MULTI-PRIMARY.md) only. Otherwise use the existing single-primary ledger. Recover missing records from actual evidence under [adoption](BACKUP-ADOPTION.md). Never start over because a ledger is missing.
2. Look for an unfinished handover or a prepared disk first. Reuse the task by identity. Resume only the requested stage. For a new disk choose the next unused label in that primary's series, checking recorded sets, proposals and actual tasks. Identify the intended dedicated destination with the operator if unclear. Never format a disk or assume an arbitrary attached drive is the target.
3. Wait for CCC to finish. Check interrupted runs against Task History, actual coverage and verification. For moves, look across the project for relocated files using available records, then resolve uncertain matches individually. Check that the new location will be backed up. Separate intentional deletions from unexplained missing media. Report genuine gaps by folder and filename. Leave unrelated cleanup and older retention settings alone.
4. For file-level metadata backups, have the editor save and pause edits, stop AI cleanly and ensure other metadata writers are idle. Include the current DIT Notes and saved Premiere project in the new task. Review other root items explicitly. Record the outgoing metadata snapshot and whether it will be refreshed. Restore the prior running state after the work, including a deferred handover.

### Prepare ahead

Use the planner in the skill while the days to exclude are complete and stable. Its outgoing list contains **all** current unassigned date folders. Compare that list to verified coverage before accepting it. If a day is incomplete, missing or too large, leave it on the incoming side or agree a card-folder split. Record that exception explicitly. Never exclude an unverified day on the strength of a proposal.

- Save a private `prepared-next.json` alongside the ledger before creating the new task. Keep the primary, outgoing and next labels, exact planned boundary, all previous exclusions, proposal and progress. Add the disk and task identities, actual filters, exports and test results as they become available. This is a Codex handover note, separate from live assignments. The app does not read it. If a switch is already pending, reconcile it before planning anything else. Re-read existing work on retry.
- Configure **only** the incoming task as manual, with the original source, dedicated destination, post-copy verification and [new task mirror policy](#mirror-new-dedicated-backups). Explain the deletion behavior and confirm authority before enabling it. Exclude every earlier assignment and the reviewed outgoing folders. Preview the resulting scope, check capacity and perform the disposable copy and restore check. If registered, use only `backup-register` for the incoming pair at this stage.
- **Stop here for preparation.** Leave the outgoing task, current set, live date assignments and Desktop Backup unchanged. Give the operator the actual two task names, the exclusions, any unfinished checks and the offline steps below to keep locally. A prepared task has no automatic start. Only call it ready for offline use once its excluded footage is covered and its setup is tested.

### If the switch happens offline

Finish between shoot days when possible. Save and close Premiere, finish transfers and edits, and use **Field Lab Stop AI** before copying project metadata.

1. Run **Backup** one last time with the outgoing disk connected. Check CCC Task History and verification. Keep the source cards for any outstanding footage.
2. Connect the prepared disk. In CCC select the prepared task by name. Check the source and destination, then use **Preview**. Expect new days since preparation, including possible overlap. If the wrong folders appear, a needed day is missing, unexpected deletions appear or the disk lacks space, leave the task idle and keep the cards.
3. Click **Start** in CCC and check Task History and verification. Double-click **Field Lab Library** to resume AI if it was running. Until Codex finishes the switch, use that CCC task directly each day. **Desktop Backup still points to the previous disk.** Late additions under an excluded day need its earlier disk.
4. When online, reconnect both backup disks and use the short offline completion request. Keep any overlap until coverage is confirmed. No manual file deletion is needed.

### Switch now or finish an offline switch

Use [the handover steps below](#rotation-with-codex). Save the pending handover before changing tasks. If there is no preparation, plan now. Otherwise use the saved boundary and actual CCC history. **Do not rerun the planner over today's entire root to infer an earlier switch.** Check for late additions, renamed folders and newly ingested dates, including backdated folders. Keep new unassigned days on the incoming disk by default. If new days have arrived, preview and verify their backup on the incoming disk before narrowing the outgoing task. Overlap may remain physically on both disks. Leave **Remove excluded files** off on both. Never prune it as part of rotation.

Reuse a prepared task, or create and test it as described above. Preview both final filters. Preserve earlier sets. If an offline run already covered the new footage, use its verification evidence. Do not repeat a completed copy just to finalize configuration. Run needed backups through CCC within the requested scope. If the incoming disk has no new footage yet, distinguish a successful disposable test from the first production backup.

Once accepted, follow the skill's [registered](../.agents/skills/field-lab-backup/SKILL.md#multiple-primary-volumes) or [single-primary](../.agents/skills/field-lab-backup/SKILL.md#stable-desktop-backup-action) binding procedure. Record the actual assignments, set the new current task and bind Desktop Backup last. Read back its task UUID against the accepted disk before clearing pending and retiring the preparation record. On interruption, resume from actual tasks and records. Do not start a second rotation. Tell the operator which disk to plug in, which button to use, what was verified and any remaining work.

## Selection model

All tasks use the same original project root as source, and a dedicated project folder on their respective backup disks as destination.

| Set | Task filter | Selected content |
| --- | --- | --- |
| Previous set 01 | Include | Its explicitly assigned completed date/card folders |
| Previous set 02 | Include | Its explicitly assigned completed date/card folders |
| Current set 03 | Exclude | Everything except the union of folders assigned to all previous sets |

CCC's Exclude mode automatically includes newly created source folders unless they fall under an excluded folder. Daily ingests therefore need no filter change. Include mode on previous disks keeps their scope explicit. Both behaviors are documented in [CCC's task-filter guide](https://support.bombich.com/hc/en-us/articles/20686509510167-Configure-the-task-filter-to-exclude-files-and-folders-from-a-task).

Rotate between completed shoot days where practical. If one day cannot fit, assign complete card folders instead. A late card added under a date owned by an earlier set belongs to that set; mark it pending and request that disk. Do not silently treat the current disk's exclusions as evidence that the late card is already backed up.

## Mirror new dedicated backups

For each **new** task, mirror the included project folders from the primary to the dedicated backup folder. In CCC choose **SafetyNet Off** where offered, or the equivalent standard mirror that removes destination-only files. Leave **Remove excluded files** off. Keep existing date filters and other destination protections intact. Check the effective result in [Preview](https://support.bombich.com/hc/en-us/articles/20686447772183-Preview-See-what-changes-CCC-will-make-to-the-destination). Never erase or repurpose a volume to enable this.

Explain once at setup that future runs remove **any** in-scope file missing from the primary, including intentional duplicate cleanups. CCC cannot distinguish a deleted duplicate from an accidentally missing original. Keep unrelated files outside the dedicated destination. [SafetyNet and snapshots](https://support.bombich.com/hc/en-us/articles/20686475366935-CCC-SafetyNet-Temporary-protection-for-destination-content) can retain older data, so a smaller current backup may not immediately free the same amount of disk space. Leave snapshot retention alone.

Test the policy on disposable folders at setup. Back up an original and a second copy, remove only the test copy from the test source, then Preview and run again. Confirm that the original restores, the second path disappears and excluded destination files remain. Record the result with the task settings. Daily runs need no extra steps.

### Existing tasks and first cleanup

Keep existing policies on update, adoption, rotation and reconnect unless the operator separately requests a change. For an authorized conversion, inspect source, destination, schedule, filters and retention in CCC. Preview first. Export the task before changing settings. Never apply a mirror to a mixed-use folder. Keep the task idle during review. Preview again after any approved change and before running.

For duplicate cleanup, compare proposed removals with the Library's Duplicates list of removed paths and retained originals (the project's duplicate redirects). Check that each retained original exists on the primary and has an independent verified backup, including on an earlier disk when dates span sets. If needed, back up the originals first. A matching filename alone proves nothing. If other paths would be removed, originals are unaccounted for or Preview is unavailable, leave the existing policy intact and report what needs attention. Do not bypass the filters or delete files by hand. Check Task History and the actual destination after the run.

## Rotation with Codex

These are the final coverage requirements. For an already prepared task, reuse its settings and saved boundary as described [above](#switch-now-or-finish-an-offline-switch). Never close the outgoing task during preparation.

Use the repository's [field-lab-backup skill](../.agents/skills/field-lab-backup/SKILL.md). The skill plans and checks the handover; CCC configuration uses its published UI controls. Limit changes to explicitly identified Field Lab tasks and preserve unrelated tasks.

1. Inspect the project, outgoing task and actual destination disk UUID/physical identity. Check capacity and CCC status. Do not interrupt an active copy.
2. Finish and verify the outgoing set's assigned footage before closing it. Record exact relative folder assignments, destination identity, task UUID and verification evidence in the private ledger.
3. Change the outgoing task to Include mode and explicitly select its assigned folders. Changing CCC's default filter mode clears conventional rules, so build and inspect the complete new selection rather than assuming the former rules survived.
4. Reuse the prepared task or create a new dedicated task for the next disk, using the same original project root. Set Exclude mode and exclude the union of every previous set's assignments. Keep new folders included by default.
5. Preview both tasks and check for gaps, unintended overlap, wrong endpoints and capacity shortfalls. Read back the complete filters and reviewed settings. Mark the new set current only after configuration is confirmed.
6. Run a disposable copy/verification/restore acceptance test before relying on a newly configured disk/task. A successful task exit alone is not sufficient backup evidence.

Retain a rotation-pending record until the handover is complete. An interrupted handover must resume from the actual CCC settings and ledger, not reset assignments or assume both task changes succeeded. Never mark a generated plan as applied configuration.

## Published-interface limitation

Bombich documents [starting and monitoring existing tasks by CLI](https://support.bombich.com/hc/en-us/articles/20686443072535-Using-the-ccc-Command-Line-Tool-to-Start-Stop-and-Monitor-CCC-Backup-Tasks), filter import through the UI, and [opening previously exported task configurations](https://support.bombich.com/hc/en-us/articles/20686444541975-Task-Organization). No published headless filter-generation/configuration API has been established.

Accordingly, do not promise fully automatic rotation from a Field Lab Desktop action. An agent with supported app-control tools can perform the authorized CCC UI changes; otherwise the operator must make them. Existing, configured CCC tasks can run offline without Codex or internet. Do not fabricate `.ccctask` or filter files, inspect private application internals, rewrite CCC preferences/databases, or substitute a different copying engine.

## Metadata and filesystem changes

Keep project metadata in the backup scope intentionally; document which metadata revision each set contains. Stop AI cleanly before CCC copies live SQLite files, or use a separately reviewed application-aware SQLite backup method. Do not copy a live database without its WAL and claim consistency. Keep private plans, labels and task exports out of Git.

Path-based filters depend on the original folder hierarchy. Finder moves and renames require assignment/filter reconciliation, including disconnected disks. Do not represent this as automatic mirroring across offline sets. Preserve backup data and existing ledgers during code updates; never delete or reset them as an upgrade workaround.

## Acceptance

Use disposable local folders and simulated task selections for skill roleplay. Cover new date folders, late footage in an old date, same-day card splits, capacity shortfalls, missing/wrong disk identities and interrupted handover. Those tests establish planning behavior only. Actual CCC UI configuration, real transfer verification, physical drive swaps and restore acceptance remain recipient-machine checks. No card erasure is automatic.
