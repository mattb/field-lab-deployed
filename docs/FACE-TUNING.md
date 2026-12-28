# Face detection and grouping

The local recognizer remains OpenCV YuNet + SFace. A detection is a reviewable face crop; an eligible embedding is separate identity evidence. Naming a small or occluded crop does not manufacture a reliable embedding or identify an audio speaker.

For newly indexed footage, Field Lab runs Apple Vision locally on the same selected stills that feed YuNet. Vision supplies locations. YuNet supplies the five landmarks used by SFace, so existing identity profiles remain usable. No additional video frames, model downloads or persistent previews are needed. The existing cap of 12 stills and two crops per still applies.

Strong YuNet detections keep priority and their original IDs. The baseline runs at 640 pixels and retries at up to 1280 when empty. A plausible missed face can trigger one additional pass at up to 960 pixels. A weaker proposal needs agreement with a Vision box or a matching detection at a different scale. The latter requires scores of at least 0.82 and 0.75. Extra crops also need the existing pixel, eye separation and sharpness checks. These are detection scores, separate from identity similarity.

A missing or slow Vision helper leaves ordinary indexing running with OpenCV. The per-clip face result records the number of Vision frames, unavailable frames and extra observations by method. If a person is still missing, open the clip’s **People** tab, choose their name and click **Add to clip**. That links them to the clip without training the recognizer on an uncertain crop.

## Grouping repeated appearances

The `face-repeat-support-v3` policy keeps the usual cosine thresholds of 0.65 for anonymous faces and 0.72 for named faces. The ordinary minimum similarity across members is 0.50, including clean observations beyond enrollment limits. A default automatic match needs at least one actual pair scoring 0.62 or more. This catches cases where an average profile looks more like a stranger than any individual view does.

Profiles the editor has combined count as one candidate. Different people who share a name still compete. If one person already appears in a frame, another pose of that person cannot claim a second detection there. An unnamed co-star with a competing match can prevent a false name assignment. The default ambiguity margin is 0.08.

After stronger matches, Field Lab checks anonymous groups confined to one clip. A match needs a centroid score of at least 0.58 and supporting comparisons at or above 0.54 spanning three distinct times and three distinct vectors. At least one actual pair must reach 0.62 and every pair must reach 0.35. Nearby competing groups must be mutually compatible, including at least 0.50 centroid similarity. Co-visible faces, rejected pairs, conflicting voice links, reviewed groups and names exclude this second pass. Custom centroid or member thresholds disable it. No voice thresholds changed.

These scores are tuning parameters. Earlier v2 calibration on 18 interview subjects and nine held-out subjects produced 85.6% and 62.1% same-person pair recall, respectively. The new trial below reuses the material and includes extra detections, so it cannot serve as independent validation.

## Supplemental detector trial

A local replay compared alpha.25 with the supplemental detector on 309 saved stills from 28 interviews. All 264 baseline observations survived unchanged. Visual inspection confirmed faces in all 23 additional crops. Vision corroborated 19 and multiple YuNet scales corroborated four. With the models loaded, the face stage took about 19 seconds versus 10 seconds. With the former grouping policy, fresh anonymous grouping produced 87 groups versus 65, with no group spanning interviews in either replay. More detections can split one person into several entries.

In 25 separate field samples scaled to the usual 960-pixel width, the detector recovered five of ten selected mirrored-sunglasses examples, compared with zero on alpha.25. These are repeated views across two days with uncertain identity across days. Four of the five recoveries came from multi-scale YuNet and one had Vision support. These samples informed tuning. They do not establish accuracy on other people or masks. Further testing should measure both missed faces and additional review work.

## Grouping trials

With the same 287 observations from the supplemental detector, grouping went from 87 to 60 groups. The share of same-recording pairs grouped together went from 66.9% to 83.6%. This uses the one-visible-person interview setup as the reference. Two observations from a still had no usable embedding. Reopening a disposable database with 87 groups and running regrouping retained all observations, reached 60 groups, and made no further merges on retry. Forward, reverse and shuffled cutaway tests produced no mixed-interview groups. Seeding one named example per eligible interview assigned 185 of 260 remaining observations to the expected name and left 75 unassigned to a name.

In a separate shot with two sunglasses wearers, 42 detections from tracked crops produced six groups in time order, down from nine. Across 15 runs with shuffled, missing and sparse samples, neither wearer joined the other. The sparse subset still produced five or six groups. This stress test used native-resolution crops to make both faces large enough to evaluate. Ordinary full-frame sampling can miss small faces. The five sunglasses detections in the first field trial still form four groups. No private test images or embeddings ship with Field Lab.

## Existing projects: face-only maintenance

Use the prepared release's Python and CLI. Planning is read-only:

```sh
/path/to/release/.venv/bin/python /path/to/release/dit_notes.py tune-faces /path/to/project
/path/to/release/.venv/bin/python /path/to/release/dit_notes.py tune-faces /path/to/project --run
```

Apply only when ingestion is quiet. The command checks existing sealed analysis, makes a SQLite backup, and examines selected stills that have **no saved face observation**. It adds new crops in `_DIT_NOTES/face-maintenance/`, leaving original files and sealed transcript/caption results intact. It does not search between selected stills or recover a second person in a frame that already has a detection.

Crops are durably sealed before one SQLite transaction appends observations and groups faces. Existing observations, operator labels, voice data and annotations are retained. A deterministic job/audit marker makes resuming safe after an interruption; search publication resumes independently if it fails. Projection-only publication does not regroup voices or inherit notes. Do not restore the backup over subsequent operator edits as a routine retry.

Adding the supplemental detector leaves the ordinary analysis profile unchanged. The face-only job tracks its own detector policy. If Vision fails during that job, rerun it when Vision is available. The installer does not start a backfill automatically.
