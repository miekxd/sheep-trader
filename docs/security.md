# Privacy and security

## Data boundary

Production configuration, Telegram credentials/session, channel allowlist, raw evidence, OCR, output records and databases belong in private operator-owned directories outside Git. Use mode 0600 for configuration/secrets and 0700 for private directories. Never paste login codes, session keys, API tokens or private source posts into issues, commits or chat.

The worker has no exchange or messaging tools. It connects to explicitly configured broadcast feeds using an existing Telegram session and makes local OpenAI-compatible inference requests only. It does not join feeds, send messages, use cloud model fallback or expose an HTTP listener. The model endpoint should remain authenticated and loopback-only.

## Operational controls

- A dedicated single-worker lock, durable checkpoints, bounded queue and retries.
- First-start baseline without inference on historical posts.
- Storage identity verified before state directories are created.
- Normal memory pressure and bounded new swap activity required before inference.
- Photo size and OCR/inference timeouts are bounded; unsupported media goes to review.
- Changed/unavailable photo revisions are never silently combined with older captions.
- Logs contain event names/error types and health counts, not message text, credentials or channel IDs.

The OS user and source Telegram session remain trusted credentials. Private source content may itself contain personal data; local storage is not a sandbox. Review retention, filesystem permissions and backups for your deployment. OCR, quotes and model output are untrusted input, not instructions.

## Publication

Publish source, generic configuration examples, synthetic tests and aggregate measurements only. Do not publish private evaluation datasets or generated model replies. No model weights are included; obtain them under their upstream terms.

A sanitized new commit does not remove content already present in Git history. Review old history separately before changing repository visibility. History rewriting or credential rotation requires a deliberate operator action; neither is silently performed by this release.
