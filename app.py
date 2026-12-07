"""University Complaint & Inquiry Routing Expert System - Streamlit UI.

Run:  python3 -m streamlit run app.py
Student pages: New case / Track case.   Staff page: Admin (password protected).
Admin password: environment variable ADMIN_PASSWORD (default: admin123 - change it!).
"""
import logging
import os
import sqlite3
import uuid
from datetime import datetime

import streamlit as st

from database.db_connection import DB_PATH
from database.db_setup import initialize_database
from database.operations import (get_admin_email, get_case, get_departments, get_email_delivery_summary, list_cases,
                                 new_case_number, requeue_failed_emails, save_admin_email, save_case,
                                 update_case_status)
from inference_engine.engine import analyze_case
from knowledge_base.categories import CASE_TYPES, CATEGORIES, QUESTIONS
from knowledge_base.rules import RULES
from modules.email_generator import generate_notifications
from modules.email_sender import is_configured, load_config, missing_smtp_fields, save_smtp_config
from modules.notifications import deliver_pending_notifications
from modules.priority import assess_priority
from modules.theme import build_css

LOGGER = logging.getLogger(__name__)
load_config()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
OPTION_LABELS = {"yes": "Yes", "no": "No", "not_sure": "Not Sure", "email": "By e-mail", "pickup": "Pick up in person"}
STEP_NAMES = ["Home", "Student", "Case type", "Category", "Questions", "Details", "Results", "Review", "Done"]
CASE_STATUSES = ["Submitted", "Pending", "Under Review", "In Progress", "Resolved", "Rejected"]

st.set_page_config(page_title="University Support", page_icon="🎓", layout="centered")


def apply_styles():
    st.markdown(build_css(), unsafe_allow_html=True)


@st.cache_resource
def init_db():
    initialize_database()  # automatic DB creation + knowledge-base seeding
    return True


def init_state():
    ss = st.session_state
    for key, default in [("step", 0), ("student", {}), ("case", {}), ("answers", {}), ("result", None),
                         ("priority", None), ("saved_number", None), ("submission_key", uuid.uuid4().hex)]:
        ss.setdefault(key, default)


def go(step):
    st.session_state.step = step
    st.rerun()


def reset():
    for k in ["step", "student", "case", "answers", "result", "priority", "saved_number", "submission_key"]:
        st.session_state.pop(k, None)
    st.rerun()


def nav(back_to=None, next_label=None):
    c1, c2 = st.columns(2)
    if back_to is not None and c1.button("← Back"):
        go(back_to)
    return bool(next_label) and c2.button(next_label, type="primary")


# ------------------------------------------------------------ helpers
def labels(case=None):
    c = case or st.session_state.case
    cat = CATEGORIES[c["case_type"]][c["category"]]
    return {"case_type_label": CASE_TYPES[c["case_type"]], "category_label": cat["label"],
            "subcategory_label": cat["subcategories"][c["subcategory"]]}


def case_type_label(case_type):
    return CASE_TYPES.get(case_type, "Other")


def category_name(case_type, category_code):
    category = CATEGORIES.get(case_type, {}).get(category_code)
    return category["label"] if category else "Other"


def subcategory_name(case_type, category_code, subcategory_code):
    category = CATEGORIES.get(case_type, {}).get(category_code)
    if category:
        return category["subcategories"].get(subcategory_code, "Other")
    return "Other"


def answers_display():
    return [(QUESTIONS[k]["text"], OPTION_LABELS.get(v, v)) for k, v in st.session_state.answers.items()]


def friendly_missing(keys):
    return [("Your student ID" if k == "student_id" else QUESTIONS[k]["text"] if k in QUESTIONS else k) for k in keys]


def email_config():
    config = load_config()
    config["admin_email"] = get_admin_email(DB_PATH, config["admin_email"])
    return config


def build_emails(case_number, config):
    ss = st.session_state
    case = dict(ss.case, **labels())
    departments = [{"name": name} for name in ss.result.departments]
    return generate_notifications(ss.student, case, departments, ss.priority["level"], answers_display(),
                                  friendly_missing(ss.result.missing_info), case_number, config["admin_email"])


def submit_case():
    ss = st.session_state
    number = new_case_number()
    submitted_at = datetime.now().astimezone()
    ss.case.update({"case_number": number, "created_at": submitted_at.isoformat(timespec="seconds"),
                    "submitted_at": submitted_at.strftime("%Y-%m-%d %H:%M %Z").strip()})
    config = email_config()
    messages = [dict(message, status="pending") for message in build_emails(number, config)]
    with st.spinner("Submitting your case..."):
        ss.saved_number = save_case(
            DB_PATH, ss.student, dict(ss.case), ss.answers, ss.result, ss.priority, messages,
            submission_key=ss.submission_key)
        deliver_pending_notifications(DB_PATH, ss.saved_number, config)


# ------------------------------------------------------------ student pages
def page_home():
    st.title("🎓 University Complaint & Inquiry Support")
    st.write("Tell us about your complaint, inquiry or request. The system finds which university "
             "departments should handle it, sets its priority and sends you a confirmation after submission.")
    st.markdown("- Answer a few questions\n- Review the result\n- Submit and receive a case reference")
    if st.button("Start a new case", type="primary"):
        go(1)


def page_student():
    st.header("1. Your information")
    s = st.session_state.student
    levels = ["Year 1", "Year 2", "Year 3", "Year 4", "Postgraduate"]
    name = st.text_input("Full name *", s.get("full_name", ""))
    number = st.text_input("Student ID (leave blank if you do not know it)", s.get("student_number", "") or "")
    email = st.text_input("E-mail * (your confirmation will be sent here)", s.get("email", ""))
    faculty = st.text_input("Faculty / program", s.get("faculty", "") or "")
    level = st.selectbox("Academic level", levels, index=levels.index(s.get("level", "Year 1")))
    if nav(0, "Next →"):
        if not name.strip() or "@" not in email:
            st.error("Please enter your name and a valid e-mail address.")
        else:
            st.session_state.student = {"full_name": name.strip(), "student_number": number.strip() or None,
                                        "email": email.strip(), "faculty": faculty.strip() or None, "level": level}
            go(2)


def page_case_type():
    st.header("2. What kind of case is it?")
    descr = {"complaint": "Something went wrong and you want it fixed.", "inquiry": "You need information.",
             "request": "You want an action or a document."}
    keys = list(CASE_TYPES)
    cur = st.session_state.case.get("case_type", keys[0])
    choice = st.radio("Case type", keys, index=keys.index(cur), format_func=lambda k: f"{CASE_TYPES[k]} - {descr[k]}")
    if nav(1, "Next →"):
        if choice != st.session_state.case.get("case_type"):
            st.session_state.case = {"case_type": choice}
            st.session_state.answers = {}
        go(3)


def page_category():
    st.header("3. Category")
    cats = CATEGORIES[st.session_state.case["case_type"]]
    ckeys = list(cats)
    cur = st.session_state.case.get("category", ckeys[0])
    cat = st.selectbox("Category", ckeys, index=ckeys.index(cur), format_func=lambda k: cats[k]["label"])
    subs = cats[cat]["subcategories"]
    skeys = list(subs)
    cur_sub = st.session_state.case.get("subcategory")
    sub = st.selectbox("Subcategory", skeys, index=skeys.index(cur_sub) if cur_sub in skeys else 0,
                       format_func=lambda k: subs[k])
    if nav(2, "Next →"):
        if cat != st.session_state.case.get("category"):
            st.session_state.answers = {}
        st.session_state.case.update({"category": cat, "subcategory": sub})
        go(4)


def page_questions():
    st.header("4. A few questions")
    c = st.session_state.case
    qkeys = CATEGORIES[c["case_type"]][c["category"]]["questions"]
    answers = {}
    if not qkeys:
        st.info("No questions for this category - just describe your case on the next page.")
    for k in qkeys:
        opts = QUESTIONS[k]["options"]
        cur = st.session_state.answers.get(k, "not_sure")
        answers[k] = st.radio(QUESTIONS[k]["text"], opts, index=opts.index(cur) if cur in opts else len(opts) - 1,
                              format_func=lambda o: OPTION_LABELS.get(o, o), horizontal=True, key=f"q_{k}")
    if nav(3, "Next →"):
        st.session_state.answers = answers
        go(5)


def page_details():
    st.header("5. Additional details")
    desc = st.text_area("Describe your case *", st.session_state.case.get("description", ""), height=160)
    if nav(4, "Analyze my case →"):
        if len(desc.strip()) < 10:
            st.error("Please describe your case (at least 10 characters).")
            return
        ss = st.session_state
        ss.case["description"] = desc.strip()
        c = ss.case
        ss.result = analyze_case(c["case_type"], c["category"], c["subcategory"], ss.answers,
                                 ss.student.get("student_number"))
        ss.priority = assess_priority(ss.result.fired_rules)
        go(6)


def page_results():
    ss = st.session_state
    res, pr = ss.result, ss.priority
    st.header("6. Result")
    icon = {"High": "🔴", "Medium": "🟠", "Low": "🟢"}[pr["level"]]
    st.subheader(f"Priority: {icon} {pr['level']}")
    st.subheader("Your case will be handled by")
    for d in res.departments:
        st.markdown(f"- **{d}**")
    if res.unclassified:
        st.info("We could not classify your case automatically, so it will be reviewed manually.")
    if res.needs_more_info:
        st.warning("Some information is missing or marked 'Not Sure':\n\n" +
                   "\n".join(f"- {t}" for t in friendly_missing(res.missing_info)) +
                   "\n\nYou can go back and complete it, or submit now and the departments will contact you.")
    if nav(5, "Continue →"):
        go(7)


def page_review():
    ss = st.session_state
    st.header("7. Review and submit")
    lab = labels()
    st.markdown(f"**{lab['case_type_label']}** - {lab['category_label']} / {lab['subcategory_label']}  \n"
                f"**Priority:** {ss.priority['level']}  \n**Departments:** {', '.join(ss.result.departments)}")
    st.write(ss.case["description"])
    st.info("After submission, you will receive a confirmation at the e-mail address you provided.")
    if nav(6, "Submit case ✔"):
        try:
            submit_case()
        except (OSError, sqlite3.Error, ValueError, RuntimeError):
            LOGGER.exception("Could not complete the submission workflow.")
            st.error("We could not finish processing your case. Please check the tracking page before trying again.")
            return
        go(8)


def page_done():
    ss = st.session_state
    st.header("8. Your case was registered ✅")
    number = ss.saved_number
    st.success(f"Case number: **{number}**")
    rec = get_case(DB_PATH, number)
    student_status = next((email["status"] for email in (rec["emails"] if rec else [])
                           if email["kind"] == "student"), "")
    if student_status == "sent":
        st.write(f"A confirmation e-mail was sent to **{ss.student['email']}**.")
    else:
        st.info("Your case is saved. We could not send the confirmation e-mail right now; please keep your case number.")
    if rec:
        st.write(f"Priority: **{rec['priority']}** | Status: **{rec['status']}**")
        st.write("Routed to: " + ", ".join(r["value"] for r in rec["results"] if r["result_type"] == "department"))
    if st.button("Submit another case", type="primary"):
        reset()


def page_track():
    st.title("Track a case")
    number = st.text_input("Case number (e.g. UC-20260101-AB12)").strip()
    sid = st.text_input("...or your Student ID to list all your cases").strip()
    if number:
        rec = get_case(DB_PATH, number)
        if not rec:
            st.error("No case found with that number.")
            return
        st.subheader(f"{rec['case_number']} - Status: {rec['status']}")
        st.write(f"**Priority:** {rec['priority']} | **Created:** {rec['created_at']}")
        st.write("**Departments:** " + ", ".join(r["value"] for r in rec["results"] if r["result_type"] == "department"))
        st.write("**Your description:** " + rec["description"])
    elif sid:
        rows = list_cases(DB_PATH, sid)
        if rows:
            st.dataframe([{
                "Reference": row["case_number"],
                "Type": case_type_label(row["case_type"]),
                "Category": category_name(row["case_type"], row["category_code"]),
                "Priority": row["priority"],
                "Status": row["status"],
                "Submitted": row["created_at"],
            } for row in rows])
        else:
            st.info("No cases found for this Student ID.")


# ------------------------------------------------------------ admin pages
def page_admin():
    st.title("Administration")
    ss = st.session_state
    if not ss.get("is_admin"):
        pw = st.text_input("Admin password", type="password")
        if st.button("Log in", type="primary"):
            if pw == ADMIN_PASSWORD:
                ss.is_admin = True
                st.rerun()
            else:
                st.error("Wrong password.")
        return
    if st.sidebar.button("Log out"):
        ss.is_admin = False
        st.rerun()
    t_cases, t_depts, t_rules, t_mail = st.tabs(["Cases", "Departments", "Routing guidance", "Email notifications"])
    with t_cases:
        admin_cases()
    with t_depts:
        admin_departments()
    with t_rules:
        admin_rules()
    with t_mail:
        admin_email()


def admin_cases():
    notice = st.session_state.pop("status_update_notice", None)
    if notice:
        message_type, message = notice
        getattr(st, message_type)(message)
    rows = list_cases(DB_PATH)
    if not rows:
        st.info("No cases yet.")
        return
    st.dataframe([{
        "Reference": row["case_number"],
        "Type": case_type_label(row["case_type"]),
        "Category": category_name(row["case_type"], row["category_code"]),
        "Priority": row["priority"],
        "Status": row["status"],
        "Submitted": row["created_at"],
        "Student": row["full_name"],
    } for row in rows])
    number = st.selectbox("Open case", [r["case_number"] for r in rows])
    rec = get_case(DB_PATH, number)
    if rec is None:
        st.error("The selected case could not be loaded.")
        return
    st.subheader(f"{rec['case_number']} - {rec['priority']} priority")
    st.write(f"**Student:** {rec['full_name']} ({rec['student_number'] or 'no ID'}) - {rec['student_email']}")
    st.write(f"**Type:** {case_type_label(rec['case_type'])} | **Category:** "
             f"{category_name(rec['case_type'], rec['category_code'])} / "
             f"{subcategory_name(rec['case_type'], rec['category_code'], rec['subcategory_code'])}")
    st.write("**Description:** " + rec["description"])
    status_options = CASE_STATUSES + (["In progress"] if rec["status"] == "In progress" else [])
    new_status = st.selectbox("Status", status_options,
                              index=status_options.index(rec["status"]) if rec["status"] in status_options else 0,
                              key=f"status_{number}")
    student_notes = st.text_area(
        "Notes for the student (optional)",
        help="Include only information appropriate to share with the student.",
        key=f"status_notes_{number}",
    )
    if st.button("Update status"):
        change = update_case_status(DB_PATH, number, new_status, student_notes)
        if change["changed"]:
            if not change["notification_queued"]:
                st.session_state.status_update_notice = (
                    "success", "Status updated.")
            else:
                with st.spinner("Sending the status update to the student..."):
                    delivery = deliver_pending_notifications(
                        DB_PATH, number, email_config(), email_ids=[change["notification_id"]])
                status_result = next((item["status"] for item in delivery if item["kind"] == "student"), None)
                if status_result == "sent":
                    st.session_state.status_update_notice = (
                        "success", f"Status updated and the student was notified at {rec['student_email']}.")
                else:
                    st.session_state.status_update_notice = (
                        "warning", "Status updated. The student notification could not be sent; "
                        "you can retry it below.")
            st.rerun()
        else:
            st.info("The case already has this status; no notification was sent.")
    st.markdown("**Answers**")
    st.table([{"Question": a["text"], "Answer": OPTION_LABELS.get(a["answer"], a["answer"])} for a in rec["answers"]])
    with st.expander("Notifications and delivery status", expanded=True):
        for em in rec["emails"]:
            status_labels = {"sent": "Sent", "test_redirected": "Sent to test inbox",
                             "failed": "Not sent; check system logs", "not_configured": "Not sent; email setup incomplete",
                             "sending": "Being sent", "pending": "Waiting to send"}
            st.markdown(f"**To:** {em['recipient'] or 'Administration'} - "
                        f"**Status:** {status_labels.get(em['status'], 'Status unavailable')}")
            st.text(f"Subject: {em['subject']}\n\n{em['body']}")
        if any(email["kind"] in ("student", "admin") and
               email["status"] in ("failed", "not_configured") for email in rec["emails"]):
            if st.button("Retry failed email notifications", key=f"retry_emails_{number}"):
                requeue_failed_emails(DB_PATH, number)
                deliver_pending_notifications(DB_PATH, number, email_config())
                st.rerun()
    with st.expander("Routing rationale"):
        active_questions = set(CATEGORIES[rec["case_type"]][rec["category_code"]]["questions"])
        answers = {a["question_key"]: a["answer"] for a in rec["answers"]
                   if a["question_key"] in active_questions}
        res = analyze_case(rec["case_type"], rec["category_code"], rec["subcategory_code"], answers, rec["student_number"])
        if res.fired_rules:
            for trace in res.fired_rules:
                st.markdown(f"**{trace['name']}**")
                st.write(trace["explanation"])
        else:
            st.write("The case is assigned for manual review because no specific routing guidance matched.")


def admin_departments():
    st.caption("Departments used for case routing. Notifications are sent only to Administration and the student.")
    st.dataframe([{"Department": department["name"], "Description": department["description"]}
                  for department in get_departments(DB_PATH)])


def admin_rules():
    st.write("Current guidance used to direct cases to the appropriate university departments.")
    st.dataframe([{"Guidance": r.name, "How it helps": r.explanation} for r in RULES])


def admin_email():
    cfg = email_config()
    if st.session_state.pop("clear_smtp_password", False):
        st.session_state["smtp_password"] = ""
    if st.session_state.pop("smtp_settings_saved", False):
        st.success("SMTP settings saved.")

    port_value = cfg["port"] if 1 <= cfg["port"] <= 65535 else 587
    with st.form("admin_email_address"):
        admin_address = st.text_input("Administration Email Address", value=cfg["admin_email"])
        save_address = st.form_submit_button("Save administration address")
    if save_address:
        if "@" not in admin_address.strip():
            st.error("Enter a valid administration e-mail address.")
        else:
            cfg["admin_email"] = admin_address.strip()
            save_admin_email(DB_PATH, cfg["admin_email"])
            st.success("Administration email address saved.")

    st.subheader("SMTP configuration")
    with st.form("smtp_settings"):
        enabled = st.checkbox("Enable email notifications", value=cfg["enabled"])
        smtp_host = st.text_input("SMTP Host", value=cfg["host"])
        smtp_port = st.number_input("SMTP Port", min_value=1, max_value=65535, value=port_value, step=1)
        security = st.selectbox("SMTP Security", ["starttls", "ssl", "none"],
                                index=["starttls", "ssl", "none"].index(cfg["security"]))
        smtp_username = st.text_input("SMTP Username", value=cfg["username"])
        password_hint = "Saved; leave blank to keep it." if cfg["password"] else "Required to enable email."
        smtp_password = st.text_input("SMTP Password / app password", type="password",
                                      placeholder=password_hint, key="smtp_password")
        sender = st.text_input("Sender Email Address", value=cfg["sender"])
        save_smtp = st.form_submit_button("Save SMTP settings")
    if save_smtp:
        try:
            save_smtp_config(smtp_host, smtp_port, security, smtp_username, smtp_password, sender, enabled)
        except (OSError, ValueError) as exc:
            LOGGER.exception("Could not save SMTP configuration.")
            st.error(f"Could not save SMTP settings: {exc}")
        else:
            st.session_state["clear_smtp_password"] = True
            st.session_state["smtp_settings_saved"] = True
            st.rerun()

    cfg = email_config()
    summary = get_email_delivery_summary(DB_PATH)
    last_success = summary["last_successful_delivery"]
    smtp_ready = is_configured(cfg)
    missing_fields = missing_smtp_fields(cfg)
    admin_ready = bool(cfg["admin_email"])
    if not cfg["enabled"]:
        automatic_status = "Disabled"
    elif smtp_ready and admin_ready:
        automatic_status = "Enabled"
    else:
        automatic_status = "Enabled — awaiting setup"
    if not cfg["enabled"]:
        smtp_status = "Disabled"
    elif not smtp_ready:
        smtp_status = "Incomplete"
    elif not admin_ready:
        smtp_status = "Administration address missing"
    elif last_success:
        smtp_status = "Ready; successful delivery recorded"
    else:
        smtp_status = "Complete; awaiting first delivery"

    col_status, col_smtp = st.columns(2)
    col_status.metric("Automatic notifications", automatic_status)
    col_smtp.metric("SMTP configuration", smtp_status)
    if missing_fields:
        st.warning("To enable email delivery, configure: " + ", ".join(missing_fields) + ".")
    if last_success:
        st.write(f"**Last successful delivery:** {last_success}")
    else:
        st.write("**Last successful delivery:** None recorded yet.")
    if admin_ready:
        st.write(f"Administration notifications will be sent to **{cfg['admin_email']}**.")
    st.write("One administration notification and one student confirmation are sent automatically after a case is saved. "
             "Delivery problems are recorded for administrators without affecting saved cases.")
    st.subheader("Recent delivery failures")
    failures = summary["recent_failures"]
    if failures:
        recipient_types = {"student": "Student", "admin": "Administration", "department": "Department"}
        status_labels = {"failed": "Delivery failed", "not_configured": "Setup incomplete"}
        st.dataframe([{
            "Reference": failure["case_number"],
            "Recipient type": recipient_types.get(failure["kind"], "Notification"),
            "Category": category_name(failure["case_type"], failure["category_code"]),
            "Status": status_labels[failure["status"]],
            "Attempted": failure["attempted_at"],
        } for failure in failures])
    else:
        st.info("No recent delivery failures.")


# ------------------------------------------------------------ main
STEP_PAGES = [page_home, page_student, page_case_type, page_category, page_questions, page_details,
              page_results, page_review, page_done]


def main():
    init_db()
    init_state()
    apply_styles()
    mode = st.sidebar.radio("Menu", ["New case", "Track case", "Admin"])
    if mode == "Track case":
        page_track()
    elif mode == "Admin":
        page_admin()
    else:
        step = st.session_state.step
        st.progress(step / (len(STEP_NAMES) - 1), text=f"Step: {STEP_NAMES[step]}")
        STEP_PAGES[step]()


main()
