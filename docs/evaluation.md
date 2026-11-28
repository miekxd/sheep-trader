# Evaluation and release limits

The selected candidate is staged-events-v3: current-event detection, a separate fact call when needed, deterministic source-line grounding and literal evidence review. It uses the existing local Gemma 26B-A4B Q4_0 model.

Three development iterations preceded a frozen paired comparison on 24 previously unscored real-channel captions. Four synthetic controls were evaluated separately. Samples were purposive; references were assistant-labelled, not independently adjudicated. No source messages, channel identities, screenshots or per-message results are included here.

## Real-caption comparison

| Measure | Earlier all-in-one extractor | Staged candidate |
|---|---:|---:|
| Required event roles captured | 2/24 | 17/24 |
| Current plans detected | 1/5 | 5/5 |
| Expected asset labels captured | 1/11 | 9/11 |
| Targeted field/abstention checks passed | 5/7 | 4/7 |
| Spurious current-plan classifications | 0/17 | 2/17 |
| Evidence contracts passed | 23/24 | 21/24 |
| Mean latency | 2.82 s | 5.13 s |

Many earlier outputs were empty and therefore schema-valid. The staged candidate improves event coverage but has a precision/latency cost and unresolved fact regressions. These are narrow sample metrics, not production accuracy, order recall or profitability. Complete real-world crypto-perpetual order recall and actual position-linking recall remain unmeasured.

After the test, a separate conservative semantic-review flag was added for accumulation without unambiguous purchase evidence. It flagged the two observed spurious-plan cases offline. That correction is post-evaluation development work and needs a fresh independent evaluation; the table above is unchanged.

## Production disposition

The supported production use is evidence intake and human-review triage. Every output remains unapproved. All photo/OCR records require visual review. The default model runtime stays text-only. Chart-vision integration, an annotation UI, verified fills, risk sizing and order execution are outside this release.

Keep raw stage outputs and reviewer corrections distinct. Use a separate frozen holdout after any further prompt/schema change. Capture revisions going forward; a later-edited source cannot establish what was known before that edit.
