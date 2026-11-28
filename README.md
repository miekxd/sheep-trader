# Sheep Trader

Local-first Telegram research pipeline for chart posts, OCR, structured events, and human review.

**Production mode is read-only.** The service saves evidence, runs bounded local inference, and produces review records. It does not post messages, infer account fills, or place/amend/cancel orders. Legacy execution entry points remain blocked by default.

## Architecture

![Models and engines in the read-only pipeline](docs/architecture.svg)

| Component | Selected model / engine | Production behavior |
|---|---|---|
| Telegram intake | Telethon, Python | Explicit private broadcast allowlist; new messages plus bounded edit checks |
| OCR | Apple Vision `VNRecognizeTextRequest`, accurate mode | Local photo text and bounding boxes; all image-derived output requires human review |
| Event detection | Gemma 4 26B-A4B IT, Q4_0 | Keeps plans and management events even when prices are absent |
| Fact extraction | The same Gemma model, separate prompt/schema | Second call only for relevant events; source-line grounding |
| Validation | Python | Exact evidence, numeric/status checks, literal stop labels, semantic review flags |
| Replay / plan links | Python, SQLite | Explicit anchors and revision/time checks; no assumed fills |
| Chart vision | Matching Gemma projector | Tested research component, **not enabled in the production text/OCR service** |

The two LLM roles share one local model service; they are not two loaded 26B models. See [pinned components](docs/models.json), [evaluation](docs/evaluation.md), and [operations](docs/operations.md).

## What is shipped

- Durable SQLite job queue, immutable source revisions, bounded retries, crash recovery and duplicate handling.
- First-start checkpoints: no automatic historical inference/backfill.
- Storage-identity checks, memory/swap admission checks, bounded photo sizes and a single serialized worker.
- Local-only inference: no paid/cloud fallback and no agent tool execution.
- Private JSON results with raw stages, evidence, corrections and explicit review requirements.
- Offline replay and a reusable one-post analysis command.
- A macOS user-service deployment template and local health/status output.

This is a reviewer-assisted research service, **not a validated trading strategy**. Missing image-only facts, ambiguous asset identity, discrete price levels, and position references can remain unresolved. The web diagram is documentation, not an annotation dashboard. Label Studio or another annotation frontend is not installed by this release.

## Quick start

Python 3.9+ compatible; the release is tested with Python 3.9 and 3.14, and CI uses Python 3.12. Apple Silicon supervision can use the existing macOS interpreter with the pinned pure-Python dependencies. Use an existing compatible local model endpoint; no model is downloaded by the service.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-production.txt
.venv/bin/python -m unittest discover -s tests -v
```

Configure private credentials and channels outside the checkout, then follow [operations](docs/operations.md). Start with one bounded cycle:

```sh
.venv/bin/python -m scripts.run_review_service --config /private/path/config.json --once
.venv/bin/python -m scripts.run_review_service --config /private/path/config.json --status
```

A pre-authenticated Telegram user session is required. The service never requests or logs a login code. Do not start legacy `main.py` or `scripts.test_pipeline` for production review; those are execution-oriented code paths and are guarded.

## Review and replay

Every result is unapproved. A valid JSON schema, OCR confidence or grounded source line is not proof of correct semantics or an executable order. Keep model predictions separate from human labels.

```sh
.venv/bin/python -m scripts.analyze_events --dataset /private/path/dataset \
  --channel-id PRIVATE_CHANNEL_ID --message MESSAGE_ID --output /private/path/new-result.json
.venv/bin/python -m scripts.replay_events --input /private/path/replay-input.jsonl \
  --output-dir /private/path/new-replay-directory
```

The replay command is offline and refuses an existing output directory. It links observed source plans, not actual account positions. Production result records and replay inputs use different schemas; conversion must preserve source identities and revisions rather than treating model repetitions as source edits.

## Privacy

Keep tokens, phone numbers, Telegram IDs, session files, raw posts, screenshots, runtime databases, logs and model outputs out of Git. The service writes these only to operator-configured private locations. Its health output contains counts and error types, not message text or channel identities. See [privacy and security](docs/security.md).

No public HTTP listener, trading integration, automatic Telegram replies, or Hermes model-default changes are required by this service.
