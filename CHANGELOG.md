# Changelog

## Latest update

- `modules/theme.py` (new) and `.streamlit/config.toml` (new) — one central color palette (teal by default, indigo and burgundy presets) used by the app, by Streamlit's built-in widgets and by the HTML emails.
- `app.py` — styles now come from the theme module; Update status sends the queued status email immediately (with a spinner) and reports the exact outcome, naming the student's address; removed a stray line from the file docstring.
- `database/operations.py` — a status change now queues a student email for every case type (previously complaints only); `claim_pending_emails` can be limited to specific email ids.
- `modules/notifications.py` — `deliver_pending_notifications` accepts `email_ids` so only the status email is sent/reported.
- `modules/email_generator.py` — status email wording follows the case type (complaint / inquiry / request); colors come from the theme.
- `tests/test_cases.py` — replaced the old "non-complaint sends no email" test with tests for all case types, targeted delivery, and theme/config consistency (56 tests).

## Previous update

- `app.py` — refreshed accessible colors and typography; human-readable case labels; configurable single administration recipient and SMTP settings; automatic post-save delivery and retry of student/admin messages; safe delivery summaries; legacy answers are filtered from current routing explanations.
- `knowledge_base/categories.py` — capped every category at three questions or fewer, removed obsolete prompts, and retained three-state answers and validation.
- `inference_engine/engine.py` — validates submitted answers before inference; Not Sure remains missing information.
- `knowledge_base/rules.py` — updated payment escalation and login guidance to use the reduced question set without adding rules.
- `database/db_setup.py` — additive migration for submission idempotency, notification delivery metadata, and the saved administration address.
- `database/operations.py` — persists queued notifications with cases, atomically claims the two supported notification kinds, requeues failures, and reports delivery summaries.
- `modules/email_generator.py` — professional plain-text and escaped HTML templates for student confirmations and administration notifications.
- `modules/email_sender.py` — environment and `.env` SMTP configuration, Admin UI persistence that preserves blank-password credentials, multipart mail, a single administration recipient, and internal delivery error logging.
- `modules/notifications.py` — reusable post-commit delivery of persisted notifications and internal outcome recording.
- `tests/test_cases.py` — coverage for short questionnaires, three answer states, legacy database migration, idempotency, HTML safety, and delivery outcomes.
- `.env.example` — placeholder SMTP configuration and default administration recipient.
- `.gitignore` — excludes `.env`, runtime database files, caches, and local virtual environments.
- `README.md` — setup, email configuration, routing explanation, testing, and project map.
- `CHANGELOG.md` — file-by-file summary of this update.
