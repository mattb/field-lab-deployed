# Asset tags

The selected asset has a prominent **Tags** field above its player, for both video and audio. It uses [react-tag-autocomplete](https://github.com/i-like-robots/react-tag-autocomplete), bundled for offline use. Type a tag and press comma or Enter to add it, or choose an existing project tag from the suggestions. Click a tag's remove button to untag the asset. Additions and removals save automatically; leaving the field saves unambiguous text. A possible typo stays in the field until you choose the existing tag or create the new spelling. Suggestions refresh on focus and after saves. Selected tags are excluded from suggestions. The Untagged badge, filter and count follow the edit immediately. **Saving…** changes to **Saved** after the project confirms the change. You can switch clips while it saves.

Tags describe the whole asset. Notes can still carry their own **Note tags**; those supply autocomplete suggestions but are never silently promoted to asset tags. Tag vocabulary is project-local and starts empty. Removing a tag from an asset retains its spelling in autocomplete history.

## Reuse and tidy tags

Click the empty tag field for recent choices. Type a few letters to see matching tags with groups and clip counts. For a spelling like “Canada Galcier”, choose **Canada Glacier** or deliberately choose **Create**. In a comma-separated paste, clear matches save while possible typos wait for your choice.

Expand **Tags** in the sidebar. If **Possible duplicates** appears, open it and check the name, group and file count on both sides. **Merge into** keeps the target name and its group. **Swap** reverses the direction. **Undo** restores the previous assignments. In a multi-drive library, select the drive to edit first.

## Persistence and recovery

The project SQLite database is authoritative. Asset assignments, vocabulary, revision and audit record commit in one durable transaction. Updates require the revision that was read: concurrent edits return a conflict and preserve the typed entry for review. The viewer automatically retries interrupted saves twice. It recognizes a lost acknowledgment when the saved tags match the original request. If the connection stays down, **Retry save** is available. Browser drafts are scoped to project and asset, with local storage recovery when available. Reopening an editable clip resumes an unconflicted draft automatically. Browser drafts are not durable project metadata until the save succeeds; storage-disabled browsers retain drafts only for that page session.

Names normalize Unicode and whitespace and deduplicate without regard to case; the first project spelling is retained. A tag cannot contain commas, control characters or line separators. Limits are 64 tags per asset and 100 characters per tag.

`GET /api/asset-tags?content_id=...` returns assignments, project vocabulary and asset revision. `POST /api/asset-tags` accepts `content_id`, `tags` (an array of names), and `base_revision`. A stale revision returns HTTP 409 with current saved values. Tags remain associated with the existing content identity, independent of the asset's folder location.

## Search and Premiere

Tags use the existing Orama index. Dedicated operator-tag records support text search, and stable tag IDs permit exact facet matching or intersections. No additional model or embedding pass is needed. A whole-asset tag is not evidence that a person or event appears at a particular timestamp.

The [Premiere bridge](PREMIERE-BRIDGE.md) syncs saved tags to **Field Lab → Tags** in the paired project. Each Search Bin matches a tag ID, so “Sea ice” and “Sea ice cream” remain separate. Remove a tag to remove that membership on the next sync. The source clip stays in the project. [People](PEOPLE.md) has a separate set of Search Bins.

## Verification

Tests use disposable projects: API validation, save/reopen, shared index projection, exact tag facets, optimistic conflicts, Unicode normalization, browser draft recovery, and process interruption before/after commit. The browser smoke test exercises autocomplete, comma-separated entry, blur-save and reload persistence. No live project database or verified original media is changed by these tests.
