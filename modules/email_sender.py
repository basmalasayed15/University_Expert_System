"""SMTP delivery configured from environment variables or a local .env file."""
import json
import logging
import os
import smtplib
import ssl
import tempfile
from email.message import EmailMessage

from database.db_connection import BASE_DIR

TIMEOUT = 15
LOGGER = logging.getLogger(__name__)
ENV_PATH = os.path.join(BASE_DIR, ".env")
DEFAULTS = {"enabled": True, "host": "smtp.gmail.com", "port": 587, "security": "starttls",
            "username": "", "password": "", "sender": "",
            "admin_email": "university.support.test@gmail.com"}


def _load_dotenv():
    """Load simple KEY=VALUE entries without overriding process environment."""
    try:
        with open(ENV_PATH, encoding="utf-8") as env_file:
            for line in env_file:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key, value = key.strip(), value.strip()
                if len(value) >= 2 and value[0] == value[-1] == '"':
                    try:
                        value = json.loads(value)
                    except json.JSONDecodeError:
                        value = value[1:-1]
                elif len(value) >= 2 and value[0] == value[-1] == "'":
                    value = value[1:-1]
                os.environ.setdefault(key, value)
    except OSError:
        return


def load_config():
    _load_dotenv()
    port_text = os.environ.get("SMTP_PORT", str(DEFAULTS["port"])).strip() or str(DEFAULTS["port"])
    try:
        port = int(port_text)
    except ValueError:
        LOGGER.warning("SMTP port configuration is invalid.")
        port = 0
    security = os.environ.get("SMTP_SECURITY", "ssl" if port == 465 else "starttls").lower()
    if security not in ("starttls", "ssl", "none"):
        LOGGER.warning("SMTP security configuration is invalid; STARTTLS will be used.")
        security = "starttls"
    return {
        "enabled": os.environ.get("EMAIL_ENABLED", "true").strip().lower() not in ("0", "false", "no"),
        "host": os.environ.get("SMTP_HOST", "").strip() or DEFAULTS["host"],
        "port": port,
        "security": security,
        "username": os.environ.get("SMTP_USERNAME", ""),
        "password": os.environ.get("SMTP_PASSWORD", ""),
        "sender": os.environ.get("SENDER_EMAIL", ""),
        "admin_email": DEFAULTS["admin_email"],
    }


def missing_smtp_fields(cfg):
    """Return user-facing SMTP fields that are empty or invalid."""
    missing = []
    if not str(cfg.get("host", "")).strip():
        missing.append("SMTP host")
    try:
        port = int(cfg.get("port", 0))
    except (TypeError, ValueError):
        port = 0
    if not 0 < port <= 65535:
        missing.append("SMTP port")
    if not str(cfg.get("username", "")).strip():
        missing.append("SMTP username")
    if not cfg.get("password"):
        missing.append("SMTP password/app password")
    if not str(cfg.get("sender", "")).strip():
        missing.append("Sender email address")
    if str(cfg.get("host", "")).strip().lower() == "smtp.gmail.com" and (
            port != 587 or cfg.get("security") != "starttls"):
        missing.append("Gmail SMTP must use port 587 with STARTTLS")
    return missing


def is_configured(cfg):
    return bool(cfg.get("enabled") and not missing_smtp_fields(cfg))


def _write_dotenv(updates):
    """Update only supplied keys while preserving other local configuration."""
    try:
        with open(ENV_PATH, encoding="utf-8") as env_file:
            lines = env_file.readlines()
    except FileNotFoundError:
        lines = []

    updated_lines = []
    written = set()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            updated_lines.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in updates:
            updated_lines.append(f"{key}={json.dumps(updates[key])}\n")
            written.add(key)
        else:
            updated_lines.append(line)
    for key, value in updates.items():
        if key not in written:
            updated_lines.append(f"{key}={json.dumps(value)}\n")

    directory = os.path.dirname(ENV_PATH)
    fd, temporary_path = tempfile.mkstemp(prefix=".env.", dir=directory, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as env_file:
            env_file.writelines(updated_lines)
            env_file.flush()
            os.fsync(env_file.fileno())
        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, ENV_PATH)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


def save_smtp_config(host, port, security, username, password, sender, enabled):
    """Persist SMTP settings locally without clearing a saved password on blank input."""
    current = load_config()
    try:
        port = int(port)
    except (TypeError, ValueError):
        port = 0
    if security not in ("starttls", "ssl", "none"):
        security = current["security"]
    candidate = {
        "enabled": bool(enabled),
        "host": host.strip() or current["host"],
        "port": port or current["port"],
        "security": security,
        "username": username.strip() or current["username"],
        "password": password if password else current["password"],
        "sender": sender.strip() or current["sender"],
    }
    missing = missing_smtp_fields(candidate)
    if candidate["enabled"] and missing:
        raise ValueError("Complete these SMTP fields before enabling email: " + ", ".join(missing))

    updates = {
        "EMAIL_ENABLED": "true" if candidate["enabled"] else "false",
        "SMTP_HOST": candidate["host"],
        "SMTP_PORT": str(candidate["port"]),
        "SMTP_SECURITY": candidate["security"],
        "SMTP_USERNAME": candidate["username"],
        "SENDER_EMAIL": candidate["sender"],
    }
    if password:
        updates["SMTP_PASSWORD"] = password
    _write_dotenv(updates)
    os.environ.update(updates)


def send_email(cfg, to, subject, body, html_body=None):
    """Send one message. Returns (ok, message)."""
    try:
        configured_port = int(cfg.get("port", 0))
    except (TypeError, ValueError):
        configured_port = 0
    if str(cfg.get("host", "")).strip().lower() == "smtp.gmail.com" and (
            configured_port != 587 or cfg.get("security") != "starttls"):
        error = "Gmail SMTP requires smtp.gmail.com on port 587 with STARTTLS."
        LOGGER.error("SMTP configuration rejected before connection: Gmail requires port 587 with STARTTLS.")
        return False, error

    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["sender"], to, subject
    msg.set_content(body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    stage = "connection"
    try:
        ctx = ssl.create_default_context()
        port = int(cfg["port"])
        LOGGER.info("SMTP phase started: connection to %s:%s.", cfg["host"], port)
        if cfg.get("security") == "ssl":
            connection = smtplib.SMTP_SSL(cfg["host"], port, timeout=TIMEOUT, context=ctx)
        else:
            connection = smtplib.SMTP(cfg["host"], port, timeout=TIMEOUT)
        with connection as server:
            stage = "EHLO"
            LOGGER.info("SMTP phase started: pre-TLS EHLO.")
            response_code, _ = server.ehlo()
            LOGGER.info("SMTP pre-TLS EHLO completed with code %s.", response_code)
            if cfg.get("security") == "starttls":
                stage = "TLS negotiation"
                LOGGER.info("SMTP phase started: STARTTLS negotiation.")
                response_code, _ = server.starttls(context=ctx)
                LOGGER.info("SMTP STARTTLS completed with code %s.", response_code)
                stage = "post-TLS EHLO"
                LOGGER.info("SMTP phase started: post-TLS EHLO.")
                response_code, _ = server.ehlo()
                LOGGER.info("SMTP post-TLS EHLO completed with code %s; AUTH advertised: %s.",
                            response_code, server.has_extn("auth"))
            if cfg.get("username"):
                stage = "authentication"
                LOGGER.info("SMTP phase started: authentication.")
                server.login(cfg["username"], cfg["password"])
            stage = "sending"
            LOGGER.info("SMTP phase started: message submission.")
            refused = server.send_message(msg)
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)
        return True, "sent"
    except (OSError, smtplib.SMTPException, ssl.SSLError, ValueError) as exc:
        LOGGER.error("SMTP phase failed: %s (%s).", stage, type(exc).__name__)
        return False, f"{stage} failed: {type(exc).__name__}"


def deliver(cfg, email):
    """Deliver one generated message and return a safe status plus an internal error detail."""
    if email.get("kind") not in ("student", "admin"):
        LOGGER.warning("Unsupported notification type; message was not sent.")
        return {"status": "not_configured", "sent": False, "error": "Unsupported notification type."}
    if not is_configured(cfg):
        LOGGER.warning("Email notification skipped because SMTP configuration is incomplete.")
        return {"status": "not_configured", "sent": False, "error": "SMTP configuration is incomplete."}
    if email.get("kind") == "admin" and not cfg.get("admin_email"):
        LOGGER.warning("Administration notification skipped because no administration address is configured.")
        return {"status": "not_configured", "sent": False,
                "error": "Administration email address is not configured."}
    to = cfg["admin_email"] if email.get("kind") == "admin" else email["to"]
    ok, info = send_email(cfg, to, email["subject"], email["body"], email.get("html_body"))
    if not ok:
        LOGGER.error("Email delivery failed for %s (%s): %s", email.get("kind", "notification"), to, info)
    return {"status": "sent" if ok else "failed", "sent": ok, "error": None if ok else info}
