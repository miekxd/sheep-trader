# Repository maintenance

Production is a read-only, human-review workflow. Do not enable legacy execution markers, send Telegram messages, call exchanges or introduce cloud model fallback as part of ordinary setup.

Never commit credentials, phone numbers, channel or owner identifiers, Telegram sessions, source messages, private screenshots, runtime data or machine-specific paths. Examples use placeholders and tests use synthetic records.

Preserve immutable source revisions and compound channel/message identities privately. Do not equate plans with fills, valid schemas with accuracy, or source citations with execution permission.

Run `python -m unittest discover -s tests -v`. The runtime dependency set is `requirements-production.txt`; legacy execution dependencies are separate. Keep source changes distinct from private deployment configuration.
