# Read-only production operations

## Boundary and requirements

This worker continuously reads only an operator-specified broadcast allowlist. It writes private evidence and review records. It never joins channels, sends messages, executes agent tools or calls an exchange. It does not establish account positions or fills.

Use an existing authenticated Telegram session and an authenticated **loopback-only** OpenAI-compatible model endpoint. The pinned text model and OCR engine are documented in `models.json`. No model is downloaded or model-server default changed by this worker.

Production dependencies are `requirements-production.txt`. Legacy trading dependencies are separate. Tests require no source-channel credentials or model download.

## Private configuration

1. Put the private Telegram `.env` file and pre-authenticated session outside the repository. The worker only reads `TELEGRAM_API_ID` and `TELEGRAM_API_HASH`; it never starts a login flow.
2. Copy `docs/config.example.json` to an operator-owned private directory and fill in paths, the allowlisted numeric broadcast IDs, and the volume UUID. Do not commit the completed file.
3. Set config/secrets to mode 0600 and private directories to 0700. Channels in the public example are deliberately empty and must be configured privately.
4. Place state below the configured data-volume root. When a UUID is set, the worker validates the mounted volume before creating directories. It must never create a replacement directory for missing removable storage.
5. Compile OCR locally on macOS if needed:

```sh
mkdir -p /private/path/bin
swiftc tools/apple_ocr.swift -o /private/path/bin/apple-ocr
chmod 700 /private/path/bin/apple-ocr
```

The helper uses the OS-provided Apple Vision recognizer. It writes text, confidence and boxes; these are evidence, not verified prices.

## Start with a bounded cycle

```sh
.venv/bin/python -m scripts.run_review_service --config /private/path/config.json --once
.venv/bin/python -m scripts.run_review_service --config /private/path/config.json --status
```

The first connection checkpoints the latest message on each feed without queuing historical inference. A bounded recent edit scan stores baseline evidence without silently turning it into historical jobs. Subsequent new messages and changed known revisions are queued once. To backfill history, use a separately planned bounded collection/replay job.

## Supervision on macOS

Use a user LaunchAgent with these properties. `scripts/storage_supervisor.py` accepts `--config`, `--app-dir`, `--python`, and optional `--packages` (an internal dependency directory).

- Python runtime: keep dependencies on private internal storage. The macOS service can use `/usr/bin/python3` plus an internal `--packages` directory containing only the pinned pure-Python runtime dependencies; this avoids external-volume virtualenv startup metadata. The release suite passes on the existing macOS Python 3.9 and Python 3.14.
- Program: an internal-disk wrapper that waits for the configured data volume before executing the worker.
- `RunAtLoad=true`, `KeepAlive=true`, `ThrottleInterval=60`, `ProcessType=Background`.
- Private stdout/stderr logs; no personal source data or credentials in log messages.
- No public HTTP listener or networking/SSH changes.

Example service label: `ai.sheeptrader.review`. Substitute your actual plist/config paths:

```sh
launchctl bootstrap gui/$(id -u) /private/path/review-service.plist
launchctl print gui/$(id -u)/ai.sheeptrader.review
launchctl bootout gui/$(id -u)/ai.sheeptrader.review
```

Do not boot out or restart the shared model/Hermes services just to restart this worker. The worker holds a single-process lock and serializes inference. A second worker refuses to run.

User LaunchAgents run after the user session starts; they do not bypass FileVault preboot unlock or guarantee unattended cold-boot recovery. No reboot, FileVault, auto-login, SSH or network configuration is changed by this release.

## Data and queue behavior

The configured state directory contains:

- `raw/`: immutable private source revisions keyed by SHA-256.
- `images/` and `ocr/`: size-bounded downloaded photos and cached native OCR.
- `results/`: raw model stages, grounding, corrections, review flags and source revision references.
- `review.sqlite`: checkpoints and durable pending/running/needs-review/failed jobs.

Every completed model job is `needs_review`, never approved. A schema/evidence pass is not a semantic approval. Photo-derived results are always visually unverified. Chart-vision inference is not enabled by this worker. Unsupported or unavailable media is visible in source flags.

A captured photo is fetched only if its current source media ID and caption still match the queued revision. Changed/unavailable media is not silently attached to the older caption. Edits are checked in a bounded lookback; arbitrary old edits and all deletions are **not** guaranteed captured. Historical revisions and image-only parent plans can be missing. These limits matter for later position-linking evaluation.

The worker pauses inference during abnormal memory pressure, excessive new swap activity, model unavailability or missing storage. Retries are bounded to three attempts with delay; failed sources remain preserved for operator review. A process crash returns interrupted jobs to pending, and matching completed result artifacts are reused to avoid unnecessary inference.

The fixed collection/inference schedule trades freshness for responsiveness: default polling is 60 seconds and one review job per cycle. Under backlog the service is not a high-frequency signal system. Check queue depth and freshness rather than assuming real-time processing.

## Health and logs

`--status` reads the private health JSON. Inspect `updated_at` as well as `status`; a stale health file does not prove a live process. Confirm the LaunchAgent PID independently. Startup phases include `starting`, `connecting` and `resolving_sources`; connection/collection waits are bounded. Expected steady states include `running`, `processing`, `paused_inference`, `degraded`, `storage_unavailable`, and `stopped`. Health contains counts and error types, not feed identities or message text.

Keep logs private. There are no automatic outbound notifications in this release. Use the raw/result artifacts locally for diagnosis, not public issue attachments. Application failures intentionally log exception types without credential-bearing URLs or source content.

## Rollback and updates

Stop only the review worker with `launchctl bootout`. Preserve state and the private config. Restore the previously recorded source revision/wrapper/plist if necessary, then run one bounded cycle before re-enabling supervision. No database or model cleanup is part of rollback.

Keep source changes separate from config/secrets. Test updates with `python -m unittest discover -s tests -v`. Queued jobs carry a pipeline fingerprint, and existing artifacts remain versioned by job key. Pending jobs from a different source/model fingerprint are marked needs_reprocess rather than silently analyzed under the wrong version. Do not silently reuse old inference after changing model identity or prompt/schema; replay source revisions deliberately in a separate evaluation before promotion.

## Background external-storage permission

On macOS, a user-service process may be able to stat the data volume yet receive PermissionError when listing or reading it, even when the same command succeeds from an interactive terminal. A ModuleNotFoundError for a package on external storage can therefore be a permission symptom, not a missing dependency.

Check Privacy & Security > Files & Folders for the interpreter/application responsible for the worker and allow Removable Volumes if available. Prefer the narrow permission over Full Disk Access. This release does not modify TCC or grant itself permissions. An operator must approve any broader access deliberately; do not disable FileVault or alter networking to work around this.

Keep the worker stopped until a background file-access diagnostic and a fresh health/PID check pass. Foreground smoke tests alone do not establish supervised readiness.
