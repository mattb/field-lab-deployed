# Portable Premiere editorial SSD after the shoot

**Status — proposal for review, December 2026.** The starting point is Field Lab alpha.32. The preparation action, proxy presets and acceptance tests described here are proposed work. No end-to-end proxy test has run yet.

**Start here next time.** Run P0 on a disposable copy of an already edited Premiere 2027 project. Use the Ninja camera recording and four DJI Mic 3 WAVs first. Prove that an edit made with the SSD alone can be finished from the originals before building batch automation.

## What the editor gets

After the expedition, connect the ThunderBlade, any Annex drives and an empty editorial SSD, provisionally 4 TB. Prepare one portable Premiere project with attached proxies, full-quality sound and everything needed to cut. Leave the camera originals on their existing drives. Preserve the field project and its Field Lab pairing.

The editor opens the same editorial project wherever they work. With both drives connected, Premiere’s **Toggle Proxies** switches picture quality on the existing clips. With the SSD alone, the editor can cut, mix, save and reopen without Field Lab, Codex, a network connection or the ingest laptop. Confirm the exact missing-media prompts during the pilot. Leave absent originals offline. Never use **Link Media** to substitute a proxy for the original.

| Connected storage | Expected result to prove |
| --- | --- |
| Editorial SSD | Proxy picture, production sound and project dependencies available |
| SSD and all original drives | Switch picture quality without rebuilding a sequence or changing the mix |
| SSD and one of several original drives | Full resolution for connected originals and proxy playback for the rest |
| Original drives alone | The field project remains available. To recover newer edits, use an independent editorial project backup and reconnect its dependencies. |

The SSD carries valuable edits. Back up the project, autosaves, original creative work and dependency records independently as editing proceeds. Proxies can be regenerated. Keep the existing CCC backups and separate original archive. Preparation leaves ingest, CCC tasks, card structure and media untouched.

## Why the October plan changes

The October 12 *Life Unearthed Season 2 Media Plan* proposed daily editorial publication, a shared Premiere Production on LucidLink, Pulsar for originals and a Resolve finishing handoff. Keep the source identity, color and conform principles. Move the large transcodes to a post-production workstation after the shoot. Prove portability on one ordinary SSD before investing in shared infrastructure.

Ariel has already organized, tagged, named, synced and edited footage. Rebuilding from an empty project would discard decisions the Library cannot reconstruct. Attaching proxies directly to the paired project would leave the edit dependent on its location and ongoing sync. Instead, take an editorial snapshot and let that copy own the cut.

## Handoff from the field project

1. Connect available primaries. Open the existing paired project and Field Lab panel. Let pending metadata, duplicate redirects and mic corrections catch up. Check the last confirmed save and what Premiere actually contains. A quiet queue alone does not establish coverage.
2. Compare the actual Premiere inventory with each primary’s catalog. Include manual imports, renamed items, moved bins and existing attachments. Distinguish intentionally removed clips from failed imports. Bring in wanted gaps explicitly. If an Annex has its own project, reconcile its unique items and sequences in the editorial copy. Never assume that a cross-drive WAV link imports every recording on that drive.
3. Save, pause automatic sync and preserve a closed backup of the field project. Use Premiere’s **Save As** for the working copy on the SSD. Record the source path first and reacquire the active project afterward. Adobe changes the active project object in place.
4. Confirm the SSD copy retains the media hierarchy, People and Tag Search Bins and memberships, transcripts, notes, markers, synced and corrected takes, existing cuts, selections, effects, grades and mixes. Preserve existing decisions about missing or relinked media.
5. Target the SSD copy explicitly for packaging. Leave the original pairing intact. The current [bridge](../ditnotes/premiere_bridge.py) requires one paired project under its ingest root. [The panel](../premiere-plugin/native.js) checks active paths and existing proxies during cleanup. It does not yet create this package.
6. Copy standalone dependencies and relink those items in the SSD copy only. Keep video masters linked to the originals and attach proxies to those same Premiere items. Save, close and reopen to check what persisted.

After handoff, edit in the SSD project. Later field changes do not flow into this snapshot automatically. A future **Refresh from Field Lab** could offer a one-way update of unchanged Field Lab-owned fields, markers and bins using the handoff baseline. Preserve editor changes and exclude automatic media relinking, reimports and sequence rewrites.

## Storage and identity

Example layout for a single editor. Keep media outside the project folder so the project can later join a Production.

```text
Antarctica Edit/
  Project/
    Life Unearthed S02 Antarctica.prproj
    Adobe Premiere Pro Auto-Save/
  Proxies/
    ThunderBlade 16Tb/20261201/Pocket4P-B-006/DCIM/DJI_001/..._Proxy.mov
    ThunderBlade Annex/...
  Audio/<primary>/<original relative path>
  Stills/
  Graphics/
  Looks/
  Field Lab/
    Media inventory.csv
    Proxy inventory.json
    Preparation report.html
    Metadata/
```

Mirror the volume, reel and relative path. Disambiguate collisions including two original extensions sharing one stem. Record the existing asset and content IDs, current source location, logical clip and any spanned components, Premiere item references, proxy path, interpretation, preset version and saved attachment state. Reuse existing fingerprints. Avoid another complete read of the shoot for identity.

Never infer identity from a filename, timestamp or camera prefix alone. After duplicate cleanup several Premiere items can legitimately reference one retained recording. Share an encode when their interpretation is compatible and check **every** item that needs the attachment. Preserve working manual associations. Keep caches and scratch renders on workstation storage where practical. Check Adobe XMP settings and verify the pilot leaves original media unchanged.

## Picture and sound

Start with **Apple ProRes 422 Proxy in QuickTime MOV**. Intraframe editing favors scrubbing, reverse playback and multiple streams. Premiere supplies a native reference preset. H.264 is a smaller alternative to evaluate if capacity requires it. HEVC has already presented codec availability issues in the field. ProRes LT costs more disk space than this offline edit calls for.

| Material | Proposed handling |
| --- | --- |
| UHD 3840×2160 | 1920×1080 |
| DCI 4096×2160 | 2048×1080 |
| Higher resolutions or unusual geometry | Qualify a proportional reduction near HD. Blindly halving 8K can produce a UHD proxy. |
| Ordinary Canon, Sony, DJI and Skydio video | Full-length native attachments at exact source playback rate, frame count, timecode, pixel aspect, field order and compatible audio layout |
| High-speed, variable-rate, spanned and RAW clips | Test each mode and actual decode. Preserve native timing, joins, retimes and frame mapping. Document any separately approved derivative. |
| Microscope footage and image sequences | Preserve scientific source, acquisition timing, frame numbering, scale and display interpretation. Collect complete sequences separately. |
| Photos, music, graphics, LUTs and external sound | Collect required files at original quality. Identify fonts, plugins, licensed assets and linked compositions that need installation or a rendered handoff. |
| Osmo 360 OSV and camera LRF | Keep Library browsing on the LRF. No automatic OSV conversions. Prepare selected framed or stitched shots only on request. |

Keep attached proxies free of watermarks, burn-ins and baked creative grades. Preserve encoded log and apply the intended viewing transform once. Record actual gamma, gamut, range, input overrides and RAW decode settings. Check snow highlights, blue shadows, faces, saturated jackets, dark interiors and scientific detail on scopes and in motion with proxies on, off and originals absent. Requalify affected presets when decode settings change. An editorial grade should remain adjustable without another transcode.

### The first sound test

The local Mic test MOV named `NJARAW_S001_S001_T007.MOV` measured UHD 24000/1001 HEVC 10-bit 4:2:2, with one ten-channel 48 kHz 24-bit PCM stream and embedded timecode. Four external WAVs are mono 48 kHz 24-bit. Treat the filename as a label. A stereo preset would lose the channel layout.

Preserve camera audio, including LTC, in the attached proxy. Keep embedded source timecode distinct from the decoded sync signal. Retain existing isolated-tone mutes, usable camera channels, individual mic tracks, waveform corrections, trims, offsets and manual mixes. Preserve both existing edits and corrected take versions. Avoid flattening takes, rerunning sync or changing source channel assignments.

Copy each complete external WAV once, including cross-volume sound, and relink the existing audio-only items to those copies in the editorial project. They stay online in either picture mode. Keep Audio separate from Proxies so disabling the proxy folder leaves production sound available. Test each mic and the start and end of a long interview.

## Will it fit?

Budget 3.2 TB on an empty 4 TB SSD, retaining 20% headroom. On an occupied destination subtract that reserve from actual free space. The field screenshot showed 60h52m16s of unique video during the shoot. Recount the actual eligible media at handoff.

Approximate decimal TB of picture alone, from [Apple’s target rates, pp. 19–20](https://www.apple.com/final-cut-pro/docs/Apple_ProRes.pdf#page=19). Multiply hours by Mb/s by 0.00045.

| ProRes Proxy | Mb/s | 61 hours | 100 hours | 150 hours |
| --- | ---: | ---: | ---: | ---: |
| 1080p24 | 36 | 0.99 | 1.62 | 2.43 |
| 1080p30 | 45 | 1.24 | 2.03 | 3.04 |
| 1080p60 | 91 | 2.50 | 4.10 | 6.14 |
| 720p24 | 18 | 0.49 | 0.81 | 1.22 |
| 720p30 | 23 | 0.63 | 1.04 | 1.55 |
| 720p60 | 45 | 1.24 | 2.03 | 3.04 |

Ten-channel PCM at the measured precision adds 5.184 GB per camera hour. Add actual standalone sound, stills and other dependencies once. Pilot representative clips per mode and replace estimates with measured output and throughput, counting embedded audio only once. If capacity is tight, offer qualified 720p ProRes for selected families, a larger SSD or a tested H.264 alternative. Get approval before reducing resolution or changing codec.

## Implementation and operator experience

**Native reference first.** In Premiere, select online source items by reel and compatible mode. Choose **Proxy → Create Proxies**, ProRes QuickTime Proxy, Half for UHD, no watermark and **Choose Location** on the SSD. Test the output in Premiere. A native attachment can exist while the job is still queued. Check for unsupported clips, including captions, growing files, altered channel mapping and Interpret Footage. Handle Dynamic Link and Audition dependencies separately.

**Automate the repetitive work after qualification.** Use Adobe Media Encoder through the public UXP APIs. Compare the result with the native reference. Test full-range `encodeFile` for ordinary independent files whose interpretation matches the source. Qualify `encodeProjectItem` against marked In/Out points, source effects and color changes. Never reset the editor’s marks. Keep complex formats on the proven native route until equivalent. Use FFprobe for inspection. No parallel custom codec pipeline is planned.

Check eligibility and existing attachments, then use `attachProxy(path, false, false)` on the intended video items. This operation cannot be undone. Verify both original and proxy paths after saving and reopening. Avoid direct project XML edits. Distinguish queued, rendered, attached and confirmed saved. Reconcile actual disk and Premiere state on restart, retry only incomplete work and keep unrelated batches moving.

Proposed Library action **Prepare editorial SSD**, optionally a post workstation shortcut. Show source drives, destination, recording hours, estimated picture and sound sizes, available space and projected remaining space. One explicit start. No automatic renders during field ingest. Limit concurrency, provide pause and resume, and make completed batches usable. Display ready recordings, copied audio, current reel, space and a measured ETA. Keep technical details in diagnostics.

Example operator messages

- “1,839 recordings are ready to edit. Connect Annex to finish the remaining three.”
- “Your completed proxies are ready. Free 86 GB to finish the remaining recordings.”

## Acceptance tests

Use real installed Premiere 2027 and Media Encoder, the actual panel when implemented, and disposable copies with existing editorial work. Record versions, presets, timing, sizes, failures and the result after reopening. Repeat on representative Antarctic footage after return. These tests belong to development and handoff, not the editor’s daily routine.

| Test | Evidence required |
| --- | --- |
| 1. Ninja and four mics | Solo each track, verify independent edits, timing and long-take drift. |
| 2. Ten camera channels | Attachment works, channel order and tone handling survive the toggle. |
| 3. Cold open on SSD alone | Eject originals, open without cached assistance and play picture and sound. |
| 4. Disconnected editing | Make a cut, save, quit and reopen with the edit intact. |
| 5. Reconnect originals | Toggle without changing cuts, framing, sync or mix. |
| 6. Prior editorial work | Preserve renamed bins, searches, markers, transcripts, nests, effects, grades and mixes. |
| 7. Repeated names and timecodes | Distinct reels resolve to the correct shots. |
| 8. Removed duplicates | Every surviving item and old cut references the intended retained source. |
| 9. Premiere or encoder crash | Resume after rendering and between attachment and save without duplicate work. |
| 10. Destination lost or full | Recover finished files, retry interrupted outputs and preserve the project. |
| 11. Marked In/Out | Check frames outside marks, both endpoints and unchanged marks. |
| 12. Log, RAW, HFR and special formats | Compare frames, color, geometry, joins and retimes per mode. |
| 13. Annex sound | Disconnect both primaries and play full external sound. |
| 14. Second Mac | Edit offline with Premiere and required third-party dependencies, without Field Lab. |
| 15. Original-only finishing | Disable proxy folder, verify every used original, export from originals and compare. |
| 16. Resolve rehearsal | Confirm source identity, framing, timing, transitions, handles and audio against the reference. |

**Decisive test.** Take only the SSD to another laptop, edit and save. Return to the workstation, reconnect originals and export that edit at full quality.

## Picture lock and later collaboration

Preserve the locked cut and its reference movie. Use a turnover copy. Bring every used original online and make proxy media unavailable. Leave full-quality sound connected, or relink the turnover copy to original WAVs for an SSD-free rehearsal. Check nests, multicam, composites, speed changes and missing effects. Turn off **Use Proxies** and **Use Previews** for finishing exports.

Follow the agreed Premiere to Resolve workflow. Generate full-resolution source-derived ProRes 422 HQ log intermediates with handles for ordinary 10-bit material, or approved 4444/XQ when needed. Preserve reel and timecode mappings, XML, look references and documented VFX exceptions. Compare the conform to the locked reference. Prepare AAF and WAV turnover separately. Return the graded picture to a clean finishing sequence and avoid applying editorial transforms twice. Defer these large renders until picture lock.

Later, distribute equivalent SSDs or publish approved media to shared storage. Pilot Premiere Productions with project locks and separate source and episode projects before simultaneous editing. Keep original archives, project backups and review exports independent. Test restore and ownership handoff before adopting LucidLink or an alternative.

## Work sequence and decisions to revisit

| Phase | Deliverable |
| --- | --- |
| P0 | Native Premiere and Media Encoder pilot with existing Mic test and edited development project. Record any unsupported modes. |
| P1 | Independent editorial project, inventory, capacity estimate, SSD sound and dependencies. |
| P2 | Qualified encoding automation, attachment, progress, recovery and diagnostics. |
| P3 | Actual returned footage, multiple drives, independent workstation and finishing rehearsal. |
| P4 | Optional metadata refresh, shared storage and multi-editor Productions. |

Decide after P0 which formats qualify for automation and how to handle exceptions. Decide after measuring the shoot whether 4 TB is enough. Confirm editorial ownership, additional source projects and any ongoing metadata requirements before handoff.

## Reading and implementation references

- *Life Unearthed Season 2 Media Plan*, October 12, 2026. Private production reference.
- Blain Brown, *The Filmmaker’s Guide to Digital Imaging*, chapters 7, 10, 11 and 12. Codec choice, original preservation, conform and timecode.
- Alexis Van Hurkman, *Color Correction Handbook*, chapters 1 and 10, and *Color Correction Look Book*, chapter 8. Conform, QC and LUT assumptions.
- Steve Hullfish, *The Art and Technique of Digital Color Correction*, chapter 1. Monitoring and scopes.
- [Field Lab operations](OPERATIONS.md), [Premiere audio](../ditnotes/premiere_audio.py) and [native sequence commands](../premiere-plugin/commands.js).
- Adobe [Create Proxies](https://helpx.adobe.com/premiere/desktop/organize-media/ingest-proxy-workflow/create-proxies.html), [Attach Proxies](https://helpx.adobe.com/premiere/desktop/organize-media/ingest-proxy-workflow/attach-proxies-to-full-resolution-media.html), [workflow limitations](https://helpx.adobe.com/premiere/desktop/organize-media/ingest-proxy-workflow/ingest-and-proxy-workflow.html) and [export settings](https://helpx.adobe.com/premiere/desktop/organize-media/ingest-proxy-workflow/export-proxies.html).
- Adobe UXP [Project](https://developer.adobe.com/premiere/uxp/ppro-reference/classes/project), [EncoderManager](https://developer.adobe.com/premiere/uxp/ppro-reference/classes/encodermanager) and [ClipProjectItem](https://developer.adobe.com/premiere/uxp/ppro-reference/classes/clipprojectitem). Recheck installed version support at implementation.
