# Field Lab

Offline media indexing for a filmmaker doing camera and data wrangling alone.

**OffShoot Pro → verified media drive → local AI indexer → CCC backup drive.**

OffShoot retains complete cards and verifies each copy. Field Lab queues verified ingests and adds full timestamped transcripts, brief visual notes, searchable stills, face/voice grouping and operator notes. A local browser provides search, identity review and chat with links to footage. Indexing leaves originals untouched. Only explicit duplicate cleanup removes verified extra copies. Generated output and durable operator edits live in each project's `_DIT_NOTES` folder.

Qwen3.5-4B handles fast ingest visual notes; Qwen3.8-27B handles agentic chat, tool planning and image inspection. Parakeet, both Qwen models, embeddings and reranking run locally using MLX; face detection/embedding uses OpenCV. Text and image retrieval share the Orama architecture. No cloud inference key is required. Model weights are downloaded from pinned upstream revisions and checked; **no footage, weights, saved chats, identities or project metadata are included here**. Third-party model and dependency licenses remain their own. See [model roles and offline preparation](docs/MODELS.md).

This is an early deployment release. Supported target: **Apple Silicon, macOS 27+, Xcode Command Line Tools**, OffShoot Pro 26.3+. First installation requires internet and enough space for models, caches, dependencies and source builds; allow at least 65 GB free. Older operating systems have not been validated. OffShoot/CCC licenses are purchased separately. CCC is configured separately after explicitly choosing the second drive.

See the [per-release changelog](CHANGELOG.md) for changes, upgrade actions and evidence limits.

## Update with Codex

On the Field Lab laptop, type only:

```text
Update this laptop’s Field Lab installation from https://github.com/mattb/field-lab-deployed
```

Codex follows the repository's [update entry point](docs/UPDATE.md), resolves the newest published release including prereleases and deploys that exact version. Alpha.34 [uses Premiere panel 0.1.22](docs/PREMIERE-UPDATE.md) and uses [preservation-only adoption](docs/MULTI-PRIMARY-ADOPTION.md): **your current ingest destination, CCC tasks and Backup binding remain unchanged**. No tag, separate skill-install prompt or long prompt is required. The new multi-volume capabilities are installed without enrolling a primary or cutting over to another drive; those actions need a later explicit request. Old migration instructions are history, not authorization to alter CCC during this update.

## Install with Codex

Paste this single prompt into Codex on the Mac you want to set up:

```text
Install the field-lab Codex skill from https://github.com/mattb/field-lab-deployed/tree/v0.1.0-alpha.34/.agents/skills/field-lab, then read its SKILL.md directly and start the first-time install process for that same release on this Mac. Continue in this turn rather than waiting for automatic skill discovery. OffShoot Pro and CCC are already installed.
```

This pins both the skill and application to the same tested release. Codex installs the skill, finds or clones the source checkout, checks the Mac, prepares the local software/models, and guides the drive configuration and acceptance tests. It asks for the ingest destination when the actual drive cannot be established from your session. No API key is needed. CCC task setup follows separately after the second physical drive is chosen.

The first-install process creates five native Desktop launchers: **Field Lab Ingest**, **Field Lab Library**, **Field Lab AI Progress**, **Field Lab Stop AI**, and **Backup**. Backup has no predefined task; the backup skill binds it after real CCC setup and updates it at each completed rotation. They follow the active release across updates, show native error alerts and run without Terminal windows. Ingest opens OffShoot; selecting the card and starting a transfer remain explicit. See [Desktop launchers](docs/DESKTOP.md).

The [skill](.agents/skills/field-lab/SKILL.md), [install prompt](docs/prompts/FIRST-INSTALL.md), [update prompt](docs/prompts/FIELD-UPDATE.md), and [operations guide](docs/OPERATIONS.md) contain the underlying steps and recovery commands. A globally installed skill locates its repository independently of its installation folder.

For a reviewed source checkout:

```sh
bash deploy/bootstrap.sh install
```

This prepares a candidate and prints its release ID. Activation, machine/drive configuration and OffShoot setup follow the operations guide. No application settings change merely from cloning or preparing. Field updates use a selected tag/commit, isolated preparation, integrity checks, a quiet-time switch and a previous release for rollback. Pending AI work resumes by reconciliation.

Do the [smoke test](docs/SMOKE-TEST.md) on your own disposable footage and a test card before field use. A successful readiness check verifies assets, not every camera codec, macOS permission or physical transfer. AI search covers sampled stills and can miss appearances. Keep cards until the required independent backup and media checks pass.

USB cameras that appear in Image Capture instead of as disks can optionally use [MacDroid as an OffShoot folder source](docs/MACDROID-INGEST.md). A MISSION 1 PRO folder was accepted and enumerated; a full verified transfer through this adapter is still pending, and Skydio X10 compatibility is untested. MacDroid is separately installed/licensed and may cache source data. See the procedure for the verification boundary and camera-specific acceptance checks.

New dedicated CCC backups [mirror included folders](docs/BACKUP-ROTATION.md#mirror-new-dedicated-backups). Deleting a file from the primary also removes it from the corresponding backup on the next run. Excluded folders stay protected. Updates leave existing CCC tasks alone.

For a primary drive larger than the backup drives, [date-filter backup rotation](docs/BACKUP-ROTATION.md) uses one dedicated CCC task per disk. Previous tasks explicitly include their assigned date/card folders; the current task excludes all older assignments and automatically includes new ingests. CCC reads the original project folders directly. The [backup skill](.agents/skills/field-lab-backup/SKILL.md) guides planning, supported CCC UI configuration and recovery. A published headless filter configuration API has not been established, so fully autonomous rotation is not claimed.

### Switching backup disks

Connect the ingest drive and both backup disks. Use this request in Codex.

> Switch to my next Field Lab backup disk using https://github.com/mattb/field-lab-deployed/blob/main/docs/BACKUP-ROTATION.md

To get ready ahead of time, ask “Prepare my next Field Lab backup disk. Keep the current disk active.” If you switch offline, start the prepared task directly in CCC until Codex finishes the switch. See [short prompts and offline steps](docs/BACKUP-ROTATION.md#short-requests-for-codex). The same prompts work for every disk.

## Organize footage in the Library

Open **Tags** in the sidebar. Choose **Organize** to sort existing tags. Check the locations, enter **Location** under **New group**, then click **Create group & move**. The remaining ungrouped tags stay in the list so you can repeat for Team, Category or Description. Search keeps earlier selections. Choose **All tags** to regroup later. **Undo** reverses the last batch. Click **Done** to return to the Library.

For one tag, choose **+** to make a group and drag the tag into it. You can also use **… → Move to group**. Select a group to see all its clips. A clip with two tags in the group counts once.

- For a typo, choose **… → Rename**. If the right spelling already exists, choose **Merge into…** to combine the two across the library. **Delete tag** removes the tag from all its clips. Use **Undo** to reverse the last change. To take a tag off just one clip, remove it in that clip’s Tags field.
- Click an empty name or tag field for recent choices. Type part of a name to find it, even with a misspelling. Pick a suggestion or choose **Create** to keep a new spelling.
- To tidy existing names, open **People** or expand **Tags** in the sidebar and choose **Possible duplicates** when it appears. Check the proposed survivor, use **Swap** if needed, then choose **Combine into** for people or **Merge into** for tags. **Undo** restores the two entries.
- Choose **Untagged** for the whole library or open a card and check **Untagged only**. The clip stays open as you add tags so you can finish the shot before moving on.
- When browsing several drives, select the drive you want to organize before editing its tags. Each keeps its own groups. Premiere sync places managed tag Search Bins inside the corresponding groups.
- Adding a tag clears **Untagged** right away. **Saved** confirms the Library has recorded it. If a connection drops, the Library retries and keeps your draft.
- Open **People** under a clip. In **Add person to clip**, choose an existing name or type a new one and click **Add to clip**. This works even when a hood or goggles hide someone’s face.
- In Premiere’s Project panel, expand **Field Lab → People**. Double-click a name to find clips linked by hand, by a named face or by a named voice. [More about People](docs/PEOPLE.md)

## Development

Read [Building Field Lab inside Premiere](docs/PREMIERE-GOTCHAS.md) before changing the panel or bridge. It covers editorial ownership, timeline timing, recovery and the field reports that changed our tests. The [original prototype](docs/PREMIERE-BRIDGE.md), [native trials](docs/PREMIERE-NATIVE-VALIDATION.md) and [installed panel trials](docs/PREMIERE-PRODUCTION-VALIDATION.md) document different stages of development.

Application source is in `ditnotes/`, `search/`, `viewer/` and `native-progress/`. Deployment scripts are in `deploy/`. See [CONTRIBUTING.md](CONTRIBUTING.md). Earlier research and experiments are retained under `docs/research/` and `development/` as historical context; their old paths and benchmark results are not installation defaults or portable certification.

Source code is MIT licensed. See [THIRD-PARTY.md](THIRD-PARTY.md) for downloaded components and model provenance.

See [alpha.8 changes and compatibility](docs/RELEASE-v0.1.0-alpha.8.md) and [read-only static sharing](docs/STATIC-SHARING.md).

The [alpha.34 adoption procedure](docs/MULTI-PRIMARY-ADOPTION.md) preserves the established workflow during an ordinary update. [Backup setup/adoption](docs/BACKUP-ADOPTION.md) remains available for a separately requested configuration change. See [alpha.34 compatibility](docs/RELEASE-v0.1.0-alpha.34.md).

### Additional ingest primaries

The [multi-primary procedure](docs/MULTI-PRIMARY.md) and [cutover skill](.agents/skills/field-lab-cutover/SKILL.md) retain each primary’s CCC pairs and combine cached metadata/search across connected and disconnected volumes. Install/update preserves the current primary and existing CCC tasks. Use cutover only when explicitly moving future ingests to a new primary; old volumes remain browsable through local caches and keep their paired backups.
