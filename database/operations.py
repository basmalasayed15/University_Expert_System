"""CRUD helpers (parameterized SQL only)."""
import secrets
import sqlite3
from datetime import datetime

from .db_connection import get_connection
from modules.email_generator import generate_status_update


def upsert_student(conn, student_number, full_name, email, faculty=None, level=None):
    """Return student row id. Students without an ID number are inserted as new rows."""
    if student_number:
        row = conn.execute("SELECT id FROM students WHERE student_number=?", (student_number,)).fetchone()
        if row:
            conn.execute("UPDATE students SET full_name=?,email=?,faculty=?,academic_level=? WHERE id=?",
                         (full_name, email, faculty, level, row["id"]))
            return row["id"]
    cur = conn.execute("INSERT INTO students(student_number,full_name,email,faculty,academic_level) VALUES(?,?,?,?,?)",
                       (student_number or None, full_name, email, faculty, level))
    return cur.lastrowid


def new_case_number():
    return f"UC-{datetime.now():%Y%m%d}-{secrets.token_hex(2).upper()}"


def _department_id(conn, name):
    row = conn.execute("SELECT id FROM departments WHERE name=?", (name,)).fetchone()
    return row["id"] if row else None


def save_case(db_path, student, case, answers, result, priority, emails, submission_key=None):
    """Persist student, case, answers, results and e-mail logs in one transaction.

    student: dict(student_number, full_name, email, faculty, level)
    case: dict(case_type, category, subcategory, description)
    answers: {question_key: answer}; result: InferenceResult; priority: dict from assess_priority
    emails: list of notification dictionaries. They are queued, not sent, in this transaction.
    Returns the case number.
    """
    conn = get_connection(db_path)
    try:
        if submission_key:
            row = conn.execute("SELECT case_number FROM cases WHERE submission_key=?", (submission_key,)).fetchone()
            if row:
                return row["case_number"]
        sid = upsert_student(conn, student.get("student_number"), student["full_name"], student["email"],
                             student.get("faculty"), student.get("level"))
        number = case.get("case_number") or new_case_number()
        created_at = case.get("created_at") or datetime.now().astimezone().isoformat(timespec="seconds")
        cur = conn.execute("""INSERT INTO cases(case_number,submission_key,student_id,case_type,category_code,
                              subcategory_code,description,priority,created_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                           (number, submission_key, sid, case["case_type"], case["category"], case["subcategory"],
                            case["description"], priority["level"], created_at))
        cid = cur.lastrowid
        for key, ans in answers.items():
            conn.execute("INSERT INTO case_answers(case_id,question_key,answer) VALUES(?,?,?)", (cid, key, str(ans)))
        for dept in result.departments:
            conn.execute("INSERT INTO case_results(case_id,result_type,value,department_id) VALUES(?,?,?,?)",
                         (cid, "department", dept, _department_id(conn, dept)))
        for act in result.actions:
            conn.execute("INSERT INTO case_results(case_id,result_type,value) VALUES(?,?,?)", (cid, "action", act))
        for key in result.missing_info:
            conn.execute("INSERT INTO case_results(case_id,result_type,value) VALUES(?,?,?)", (cid, "missing_info", key))
        for t in result.fired_rules:
            conn.execute("INSERT INTO case_results(case_id,result_type,value,rule_id,explanation) VALUES(?,?,?,?,?)",
                         (cid, "rule", t["name"], t["rule_id"], t["explanation"]))
        for em in emails:
            conn.execute("""INSERT INTO email_logs(case_id,department_id,recipient,subject,body,html_body,kind,status)
                            VALUES(?,?,?,?,?,?,?,?)""",
                         (cid, _department_id(conn, em.get("department")), em["to"], em["subject"], em["body"],
                          em.get("html_body", ""), em.get("kind", "department"), em.get("status", "pending")))
        conn.commit()
        return number
    except sqlite3.IntegrityError:
        conn.rollback()
        if submission_key:
            row = conn.execute("SELECT case_number FROM cases WHERE submission_key=?", (submission_key,)).fetchone()
            if row:
                return row["case_number"]
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_case(db_path, case_number):
    """Full case record with answers, results and e-mails, or None."""
    conn = get_connection(db_path)
    try:
        case = conn.execute("""SELECT c.*, s.full_name, s.student_number, s.email AS student_email
                               FROM cases c JOIN students s ON s.id=c.student_id WHERE c.case_number=?""",
                            (case_number,)).fetchone()
        if not case:
            return None
        out = dict(case)
        out["answers"] = [dict(r) for r in conn.execute(
            """SELECT q.question_key, q.text, a.answer FROM case_answers a JOIN questions q ON q.question_key=a.question_key
               WHERE a.case_id=?""", (case["id"],))]
        out["results"] = [dict(r) for r in conn.execute(
            "SELECT result_type,value,rule_id,explanation FROM case_results WHERE case_id=?", (case["id"],))]
        out["emails"] = [dict(r) for r in conn.execute(
            "SELECT recipient,subject,body,kind,status,sent_at FROM email_logs WHERE case_id=?", (case["id"],))]
        return out
    finally:
        conn.close()


def list_cases(db_path, student_number=None):
    conn = get_connection(db_path)
    try:
        sql = """SELECT c.case_number,c.case_type,c.category_code,c.priority,c.status,c.created_at,s.full_name,s.student_number
                 FROM cases c JOIN students s ON s.id=c.student_id"""
        params = ()
        if student_number:
            sql += " WHERE s.student_number=?"
            params = (student_number,)
        return [dict(r) for r in conn.execute(sql + " ORDER BY c.id DESC", params)]
    finally:
        conn.close()


def get_departments(db_path):
    conn = get_connection(db_path)
    try:
        return [dict(r) for r in conn.execute("SELECT name,description FROM departments ORDER BY id")]
    finally:
        conn.close()


def get_admin_email(db_path, default):
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT setting_value FROM app_settings WHERE setting_key='admin_email'").fetchone()
        return row["setting_value"] if row else default
    finally:
        conn.close()


def save_admin_email(db_path, email):
    conn = get_connection(db_path)
    try:
        conn.execute("""INSERT INTO app_settings(setting_key,setting_value) VALUES('admin_email',?)
                        ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value""", (email,))
        conn.commit()
    finally:
        conn.close()


def update_case_status(db_path, case_number, status, student_notes=None):
    """Save a status change and queue its student email in one transaction."""
    conn = get_connection(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        case = conn.execute(
            """SELECT c.id,c.status,c.case_number,c.case_type,c.category_code,s.full_name,s.email
               FROM cases c JOIN students s ON s.id=c.student_id WHERE c.case_number=?""",
            (case_number,),
        ).fetchone()
        if not case:
            raise LookupError(f"Case {case_number} does not exist.")
        previous_status = case["status"]
        if previous_status == status:
            conn.commit()
            return {"changed": False, "notification_queued": False,
                    "previous_status": previous_status, "status": status}

        conn.execute("UPDATE cases SET status=? WHERE id=?", (status, case["id"]))
        # Every case type (complaint, inquiry, request) notifies the student about a status change.
        updated_at = datetime.now().astimezone().isoformat(timespec="seconds")
        category = conn.execute(
            """SELECT label FROM categories
               WHERE case_type=? AND category_code=? AND subcategory_code IS NULL
               ORDER BY id LIMIT 1""",
            (case["case_type"], case["category_code"]),
        ).fetchone()
        notification = generate_status_update(
            case["full_name"], case["email"], case["case_number"],
            category["label"] if category else case["category_code"],
            previous_status, status, updated_at, student_notes,
            case_type=case["case_type"],
        )
        cursor = conn.execute(
            """INSERT INTO email_logs(case_id,recipient,subject,body,html_body,kind,status)
               VALUES(?,?,?,?,?,'student','pending')""",
            (case["id"], notification["to"], notification["subject"], notification["body"],
             notification["html_body"]),
        )
        notification_id = cursor.lastrowid
        conn.commit()
        return {
            "changed": True,
            "notification_queued": notification_id is not None,
            "previous_status": previous_status,
            "status": status,
            "notification_id": notification_id,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_email_delivery_summary(db_path, limit=10):
    """Return aggregate delivery timestamps and safe metadata for recent issues."""
    conn = get_connection(db_path)
    try:
        last_success = conn.execute(
            """SELECT MAX(sent_at) AS sent_at FROM email_logs
               WHERE sent_at IS NOT NULL AND kind IN ('student','admin')""").fetchone()["sent_at"]
        failures = [dict(row) for row in conn.execute(
            """SELECT c.case_number,c.case_type,c.category_code,e.kind,e.status,
                      COALESCE(e.updated_at,e.created_at) AS attempted_at
               FROM email_logs e JOIN cases c ON c.id=e.case_id
               WHERE e.status IN ('failed','not_configured') AND e.kind IN ('student','admin')
               ORDER BY COALESCE(e.updated_at,e.created_at) DESC,e.id DESC LIMIT ?""",
            (limit,))]
        return {"last_successful_delivery": last_success, "recent_failures": failures}
    finally:
        conn.close()


def claim_pending_emails(db_path, case_number, email_ids=None):
    """Atomically mark queued notifications as sending and return only those rows.

    email_ids limits the claim to specific e-mail_log rows (used for the status-update e-mail so that
    the result shown to the administrator always refers to that exact message)."""
    conn = get_connection(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        sql = """SELECT e.id,e.recipient AS "to",e.subject,e.body,e.html_body,e.kind
                 FROM email_logs e JOIN cases c ON c.id=e.case_id
                 WHERE c.case_number=? AND e.status='pending' AND e.kind IN ('student','admin')"""
        params = [case_number]
        if email_ids is not None:
            ids_filter = list(email_ids)
            if not ids_filter:
                conn.commit()
                return []
            sql += " AND e.id IN (" + ",".join("?" for _ in ids_filter) + ")"
            params += ids_filter
        rows = [dict(row) for row in conn.execute(sql + " ORDER BY e.id", params)]
        if rows:
            ids = [row["id"] for row in rows]
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"UPDATE email_logs SET status='sending' WHERE id IN ({placeholders})", ids)
        conn.commit()
        return rows
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def requeue_failed_emails(db_path, case_number):
    """Make failed student and administration notifications eligible for retry."""
    conn = get_connection(db_path)
    try:
        cursor = conn.execute(
            """UPDATE email_logs SET status='pending',error=NULL,updated_at=datetime('now')
               WHERE case_id=(SELECT id FROM cases WHERE case_number=?)
                 AND kind IN ('student','admin') AND status IN ('failed','not_configured')""",
            (case_number,))
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def update_email_status(db_path, email_id, status, error=None):
    """Persist the final, non-sensitive delivery status for a notification."""
    conn = get_connection(db_path)
    try:
        conn.execute("""UPDATE email_logs SET status=?,error=?,updated_at=datetime('now'),
                        sent_at=CASE WHEN ? IN ('sent','test_redirected') THEN datetime('now') ELSE NULL END
                        WHERE id=?""", (status, error, status, email_id))
        conn.commit()
    finally:
        conn.close()
