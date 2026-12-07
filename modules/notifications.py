"""Persisted, single-claim notification delivery workflow."""
import logging
import sqlite3

from database.operations import claim_pending_emails, update_email_status
from modules.email_sender import deliver

LOGGER = logging.getLogger(__name__)


def deliver_pending_notifications(db_path, case_number, config, email_ids=None):
    """Deliver queued messages for a saved case and persist safe status values.

    email_ids (optional) restricts delivery to those queued messages only."""
    messages = claim_pending_emails(db_path, case_number, email_ids)
    results = []
    for message in messages:
        try:
            outcome = deliver(config, message)
        except Exception as exc:
            LOGGER.exception("Notification delivery failed for case %s.", case_number)
            outcome = {"status": "failed", "error": f"Delivery failed: {type(exc).__name__}"}
        try:
            update_email_status(db_path, message["id"], outcome["status"], outcome.get("error"))
        except sqlite3.Error:
            LOGGER.exception("Could not save notification status for case %s.", case_number)
            raise
        results.append({"kind": message["kind"], "status": outcome["status"]})
    return results
