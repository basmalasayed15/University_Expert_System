"""Run with:  python -m unittest tests.test_cases -v   (or: pytest)"""
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.db_setup import SCHEMA, initialize_database
from database.operations import (get_admin_email, get_case, list_cases, requeue_failed_emails, save_admin_email,
                                save_case)
from inference_engine.engine import InferenceEngine, analyze_case
from inference_engine.explanation import build_explanation
from knowledge_base.rules import RULES, Rule
from unittest import mock

from database.operations import get_email_delivery_summary, update_case_status
from knowledge_base.categories import CATEGORIES, QUESTIONS
from modules.email_generator import (generate_admin_notification, generate_notifications,
                                     generate_student_confirmation)
from modules import email_sender
from modules.notifications import deliver_pending_notifications
from modules.priority import assess_priority

ADM, SAF, ACA = "Admissions & Registration", "Student Affairs", "Academic Affairs"
EXM, FIN, ITS, SSV = "Examinations & Assessment", "Financial Affairs", "IT & Technical Support", "Student Services"


def run(ctype, cat, sub, answers, sid="2024001"):
    r = analyze_case(ctype, cat, sub, answers, sid)
    return r, assess_priority(r.fired_rules)["level"]


class TestScenarios(unittest.TestCase):
    def test_01_financial_payment_not_reflected(self):
        r, p = run("complaint", "financial", "payment_not_reflected",
                   {"paid_fee": "yes", "has_receipt": "yes", "deadline_soon": "no"})
        self.assertEqual(r.departments, [FIN])
        self.assertEqual(p, "Low")

    def test_02_financial_multi_department_hold(self):
        r, p = run("complaint", "financial", "payment_not_reflected",
                   {"paid_fee": "yes", "has_receipt": "yes", "deadline_soon": "yes"})
        self.assertEqual(set(r.departments), {FIN, ADM})
        self.assertEqual(p, "High")
        self.assertGreaterEqual(r.cycles, 3)  # real chaining: issue -> hold -> routing

    def test_financial_no_receipt_requests_proof(self):
        r, _ = run("complaint", "financial", "payment_not_reflected",
                   {"paid_fee": "yes", "has_receipt": "no", "deadline_soon": "no"})
        self.assertIn(FIN, r.departments)
        self.assertTrue(any("proof of payment" in action for action in r.actions))

    def test_03_registration_problem(self):
        r, p = run("complaint", "registration", "course_registration_failed", {"deadline_soon": "no"})
        self.assertEqual(r.departments, [ADM])

    def test_04_registration_near_deadline(self):
        r, p = run("complaint", "registration", "course_registration_failed", {"deadline_soon": "yes"})
        self.assertEqual(set(r.departments), {ADM, ACA})
        self.assertEqual(p, "High")

    def test_05_academic_grade_appeal(self):
        r, p = run("complaint", "academic", "grade_dispute", {"prior_contact": "yes"})
        self.assertEqual(set(r.departments), {ACA, EXM})
        self.assertEqual(p, "Medium")

    def test_06_academic_misconduct(self):
        r, p = run("complaint", "academic", "instructor_issue", {"prior_contact": "no", "instructor_conduct": "yes"})
        self.assertEqual(set(r.departments), {SAF, ACA})
        self.assertEqual(p, "High")

    def test_academic_non_misconduct_answer_routes_to_academic_affairs(self):
        r, p = run("complaint", "academic", "instructor_issue",
                   {"prior_contact": "yes", "instructor_conduct": "no", "urgent": "no"})
        self.assertEqual(r.departments, [ACA])
        self.assertEqual(p, "Medium")

    def test_07_examination_problem_urgent(self):
        r, p = run("complaint", "examination", "exam_schedule_conflict", {"exam_within_week": "yes"})
        self.assertEqual(r.departments, [EXM])
        self.assertEqual(p, "High")

    def test_08_technical_login(self):
        r, p = run("complaint", "technical", "portal_login",
                   {"cannot_login": "yes", "during_exam_period": "no", "urgent": "no"})
        self.assertEqual(r.departments, [ITS])
        self.assertTrue(any("password reset" in a for a in r.actions))

    def test_09_technical_during_exam_multi_department(self):
        r, p = run("complaint", "technical", "lms_access",
                   {"cannot_login": "yes", "during_exam_period": "yes", "urgent": "no"})
        self.assertEqual(set(r.departments), {ITS, EXM})
        self.assertEqual(p, "High")

    def test_10_missing_information(self):
        r, p = run("complaint", "financial", "payment_not_reflected", {"paid_fee": "yes", "has_receipt": "not_sure"}, sid=None)
        self.assertTrue(r.needs_more_info)
        self.assertIn("has_receipt", r.missing_info)
        self.assertIn("student_id", r.missing_info)
        self.assertTrue(any("identity" in a for a in r.actions))

    def test_11_certificate_request(self):
        r, p = run("request", "certificate", "enrollment_certificate", {"delivery_method": "email", "shows_unpaid": "no"})
        self.assertEqual(r.departments, [ADM])

    def test_12_certificate_with_balance_and_graduation(self):
        r, p = run("request", "certificate", "graduation_certificate", {"delivery_method": "pickup", "shows_unpaid": "yes"})
        self.assertEqual(set(r.departments), {ADM, FIN, ACA})

    def test_13_unknown_case_fallback(self):
        r, p = run("complaint", "other", "unspecified", {})
        self.assertTrue(r.unclassified)
        self.assertEqual(r.departments, [SSV])

    def test_14_urgent_case(self):
        r, p = run("inquiry", "admissions", "deadlines", {"urgent": "yes"})
        self.assertEqual(r.departments, [ADM])
        self.assertEqual(p, "High")

    def test_15_services_safety(self):
        r, p = run("complaint", "services", "campus_safety", {"safety_concern": "yes"})
        self.assertEqual(set(r.departments), {SSV, SAF})
        self.assertEqual(p, "High")


class TestEngineProperties(unittest.TestCase):
    def test_questionnaires_are_bounded_and_rules_reference_current_questions(self):
        active_questions = {
            question
            for categories in CATEGORIES.values()
            for category in categories.values()
            for question in category["questions"]
        }
        self.assertEqual(active_questions, set(QUESTIONS))
        for case_type, categories in CATEGORIES.items():
            for category_code, category in categories.items():
                self.assertLessEqual(len(category["questions"]), 3, f"{case_type}/{category_code}")
        non_question_facts = {"case_type", "category", "subcategory", "issue", "missing", "unclassified"}
        for rule in RULES:
            for condition in rule.conditions:
                key = condition.partition("!=")[0].partition("=")[0].strip()
                if key not in non_question_facts:
                    self.assertIn(key, QUESTIONS, f"{rule.id} refers to missing question {key}")

    def test_not_sure_is_missing_not_yes_or_no(self):
        result, _ = run("complaint", "academic", "grade_dispute", {"prior_contact": "not_sure"})
        self.assertIn("prior_contact", result.missing_info)
        self.assertNotIn(ACA, result.departments)
        self.assertNotIn(EXM, result.departments)
        unsure_payment, _ = run("complaint", "financial", "payment_not_reflected",
                                {"paid_fee": "not_sure", "has_receipt": "yes", "deadline_soon": "no"})
        self.assertIn("paid_fee", unsure_payment.missing_info)
        self.assertNotIn(FIN, unsure_payment.departments)

    def test_yes_no_questions_have_three_choices_and_invalid_answers_are_rejected(self):
        for key, question in QUESTIONS.items():
            if "yes" in question["options"] or "no" in question["options"]:
                self.assertEqual(question["options"], ["yes", "no", "not_sure"], key)
        with self.assertRaises(ValueError):
            analyze_case("complaint", "academic", "grade_dispute", {"prior_contact": "maybe"})

    def test_no_duplicate_departments_or_rule_firing(self):
        r, _ = run("complaint", "financial", "payment_not_reflected",
                   {"paid_fee": "yes", "has_receipt": "yes", "deadline_soon": "yes"})
        ids = [t["rule_id"] for t in r.fired_rules]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(r.departments), len(set(r.departments)))

    def test_terminates_on_cyclic_rules(self):
        rules = [Rule("A", "a", ["x=1"], ["y=1"], ""), Rule("B", "b", ["y=1"], ["x=1"], "")]
        r = InferenceEngine(rules, max_cycles=10).run({"x": "1"})
        self.assertLessEqual(r.cycles, 10)
        self.assertEqual({t["rule_id"] for t in r.fired_rules}, {"A", "B"})

    def test_chain_through_intermediate_fact(self):
        rules = [Rule("A", "a", ["x=1"], ["mid=1"], ""), Rule("B", "b", ["mid=1"], ["department=D"], "")]
        r = InferenceEngine(rules).run({"x": "1"})
        self.assertEqual(r.departments, ["D"])
        self.assertEqual(r.cycles, 2)

    def test_explanation_traces_back_to_user_facts(self):
        r, _ = run("complaint", "financial", "payment_not_reflected",
                   {"paid_fee": "yes", "has_receipt": "yes", "deadline_soon": "yes"})
        exp = build_explanation(r)
        self.assertIn("derived by R07", exp["departments"][ADM])
        self.assertIn("given by the student", exp["departments"][ADM])

    def test_rule_ids_unique_and_complete(self):
        ids = [x.id for x in RULES]
        self.assertEqual(len(ids), len(set(ids)))
        for x in RULES:
            self.assertTrue(x.conditions and x.conclusions and x.explanation)


class TestDatabaseAndEmail(unittest.TestCase):
    def test_full_case_roundtrip(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        initialize_database(path)
        answers = {"paid_fee": "yes", "has_receipt": "yes", "deadline_soon": "yes"}
        r = analyze_case("complaint", "financial", "payment_not_reflected", answers, "S1")
        pr = assess_priority(r.fired_rules)
        student = {"student_number": "S1", "full_name": "Test Student", "email": "t@example.com"}
        case = {"case_type": "complaint", "category": "financial", "subcategory": "payment_not_reflected",
                "description": "Payment missing", "case_type_label": "Complaint",
                "category_label": "Financial", "subcategory_label": "Payment not reflected"}
        emails = generate_notifications(student, case, [{"name": name} for name in r.departments],
                                        pr["level"], [], r.missing_info, "UC-TEST", "admin@test.invalid")
        self.assertEqual(len(emails), 2)
        self.assertEqual({email["kind"] for email in emails}, {"student", "admin"})
        self.assertIn("UC-TEST", emails[0]["subject"])
        case["case_number"] = "UC-TEST"
        number = save_case(path, student, case, answers, r, pr, emails)
        self.assertEqual(number, "UC-TEST")
        rec = get_case(path, "UC-TEST")
        self.assertEqual(rec["priority"], "High")
        self.assertEqual(len(rec["emails"]), 2)
        self.assertEqual(len([x for x in rec["results"] if x["result_type"] == "department"]), 2)
        self.assertEqual(len(list_cases(path, "S1")), 1)
        self.assertIsNone(get_case(path, "NOPE"))

    def test_duplicate_submission_key_reuses_saved_case(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        initialize_database(path)
        result = analyze_case("complaint", "financial", "fee_error", {}, "S1")
        priority = assess_priority(result.fired_rules)
        case = dict(CASE, case_number="UC-IDEMPOTENT")
        first = save_case(path, STUDENT, case, {}, result, priority, [], submission_key="same-submit")
        second = save_case(path, STUDENT, dict(case, case_number="UC-IGNORED"), {}, result,
                           priority, [], submission_key="same-submit")
        self.assertEqual(first, second)
        self.assertEqual(len(list_cases(path, "S1")), 1)

    def test_existing_database_is_migrated_without_losing_cases(self):
        path = os.path.join(tempfile.mkdtemp(), "legacy.db")
        legacy_schema = SCHEMA
        for column in ("    submission_key TEXT,\n", "    html_body TEXT NOT NULL DEFAULT '',\n",
                       "    kind TEXT NOT NULL DEFAULT 'department',\n"):
            legacy_schema = legacy_schema.replace(column, "")
        legacy_schema = legacy_schema.replace(
            "CREATE TABLE IF NOT EXISTS app_settings (\n"
            "    setting_key TEXT PRIMARY KEY,\n"
            "    setting_value TEXT NOT NULL\n"
            ");\n", "")
        legacy_schema = legacy_schema.replace(
            "    status TEXT NOT NULL DEFAULT 'generated (not sent)',\n"
            "    created_at TEXT NOT NULL DEFAULT (datetime('now')),\n"
            "    updated_at TEXT,\n    sent_at TEXT,\n    error TEXT\n",
            "    status TEXT NOT NULL DEFAULT 'generated (not sent)',\n"
            "    created_at TEXT NOT NULL DEFAULT (datetime('now'))\n")
        conn = sqlite3.connect(path)
        conn.executescript(legacy_schema)
        conn.execute("INSERT INTO students(student_number,full_name,email) VALUES('S1','Test Student','student@test.invalid')")
        conn.execute("""INSERT INTO cases(case_number,student_id,case_type,category_code,subcategory_code,
                        description,priority) VALUES('UC-OLD',1,'complaint','financial','fee_error','Existing case','Low')""")
        conn.execute("""INSERT INTO email_logs(case_id,recipient,subject,body,status)
                        VALUES(1,'student@test.invalid','Existing message','Body','sent')""")
        conn.commit()
        conn.close()
        initialize_database(path)
        record = get_case(path, "UC-OLD")
        self.assertIsNotNone(record)
        self.assertEqual(record["emails"][0]["status"], "sent")
        self.assertEqual(record["emails"][0]["kind"], "department")
        conn = sqlite3.connect(path)
        case_columns = {row[1] for row in conn.execute("PRAGMA table_info(cases)")}
        email_columns = {row[1] for row in conn.execute("PRAGMA table_info(email_logs)")}
        conn.close()
        self.assertIn("submission_key", case_columns)
        self.assertTrue({"kind", "html_body", "updated_at", "sent_at", "error"}.issubset(email_columns))
        self.assertEqual(get_admin_email(path, "fallback@example.com"), "fallback@example.com")


STUDENT = {"student_number": "S1", "full_name": "Test Student", "email": "student@example.com"}
CASE = {"case_type": "complaint", "category": "financial", "subcategory": "payment_not_reflected",
        "description": "Payment missing", "case_type_label": "Complaint",
        "category_label": "Financial", "subcategory_label": "Payment not reflected"}
DEPTS = [{"name": FIN}, {"name": ADM}]
CFG = dict(email_sender.DEFAULTS, enabled=True, host="smtp.test", sender="sys@test.com", username="u", password="p",
           admin_email="admin@test.com")


def configure_smtp_mock(smtp):
    server = smtp.return_value.__enter__.return_value
    server.ehlo.return_value = (250, b"ok")
    server.starttls.return_value = (220, b"ready")
    server.has_extn.return_value = True
    return server


class TestEmailDelivery(unittest.TestCase):
    def test_student_confirmation_content(self):
        em = generate_student_confirmation(STUDENT, CASE, DEPTS, "High", [], [], "UC-1")
        self.assertEqual(em["to"], "student@example.com")
        self.assertIn("submitted successfully", em["subject"])
        self.assertIn("UC-1", em["body"])
        self.assertIn(FIN, em["body"])
        self.assertIn("Category: Financial / Payment not reflected", em["body"])
        self.assertIn("Summary: Payment missing", em["body"])
        self.assertIn("UNIVERSITY SUPPORT SYSTEM", em["html_body"])
        self.assertIn("Financial / Payment not reflected", em["html_body"])

    def test_html_template_escapes_student_content(self):
        case = dict(CASE, description="<script>alert('test')</script>")
        em = generate_student_confirmation(STUDENT, case, DEPTS, "Low", [], [], "UC-HTML")
        self.assertIn("&lt;script&gt;", em["html_body"])
        self.assertNotIn("<script>", em["html_body"])

    def test_admin_notification_contains_processing_details(self):
        case = dict(CASE, submitted_at="2026-12-02 01:00 EET")
        em = generate_admin_notification(STUDENT, case, DEPTS, "High", [], [], "UC-2", "admin@test.invalid")
        self.assertEqual(em["to"], "admin@test.invalid")
        self.assertIn("UC-2", em["body"])
        self.assertIn("Priority    : High", em["body"])
        self.assertIn("Category    : Financial / Payment not reflected", em["body"])
        self.assertIn("Description:\n  Payment missing", em["body"])
        self.assertIn("Financial Affairs, Admissions & Registration", em["body"])
        self.assertIn("2026-12-02 01:00 EET", em["body"])
        self.assertIn("New case requires attention", em["html_body"])

    def test_admin_notification_is_skipped_when_address_is_missing(self):
        em = generate_admin_notification(STUDENT, CASE, DEPTS, "High", [], [], "UC-3", "")
        result = email_sender.deliver(dict(CFG, admin_email=""), em)
        self.assertFalse(result["sent"])
        self.assertEqual(result["status"], "not_configured")
        self.assertNotIn("SMTP", result["error"])

    def test_notifications_are_student_and_admin_only(self):
        messages = generate_notifications(STUDENT, CASE, DEPTS, "High", [], [], "UC-1", "admin@test.com")
        self.assertEqual([message["kind"] for message in messages], ["student", "admin"])
        self.assertEqual([message["to"] for message in messages], ["student@example.com", "admin@test.com"])

    def test_not_sent_when_smtp_is_disabled(self):
        em = generate_student_confirmation(STUDENT, CASE, DEPTS, "High", [], [], "UC-1")
        res = email_sender.deliver(dict(CFG, enabled=False), em)
        self.assertFalse(res["sent"])

    def test_delivery_uses_configured_admin_and_exact_student_addresses(self):
        student = generate_student_confirmation(STUDENT, CASE, DEPTS, "High", [], [], "UC-1")
        admin = generate_admin_notification(STUDENT, CASE, DEPTS, "High", [], [], "UC-1", "old-admin@test.com")
        delivery_config = dict(CFG, host="smtp.gmail.com", port=587, security="starttls",
                               admin_email="university.support.test@gmail.com")
        with mock.patch("modules.email_sender.smtplib.SMTP") as smtp:
            server = configure_smtp_mock(smtp)
            server.send_message.return_value = {}
            self.assertTrue(email_sender.deliver(delivery_config, admin)["sent"])
            self.assertTrue(email_sender.deliver(delivery_config, student)["sent"])
            smtp.assert_called_with("smtp.gmail.com", 587, timeout=email_sender.TIMEOUT)
            sent = [call.args[0] for call in server.send_message.call_args_list]
            self.assertEqual(sent[0]["To"], "university.support.test@gmail.com")
            self.assertEqual(sent[1]["To"], "student@example.com")
            student_message = server.send_message.call_args_list[1].args[0]
            self.assertTrue(student_message.is_multipart())
            self.assertEqual(student_message.get_payload()[1].get_content_type(), "text/html")
            self.assertEqual([call[0] for call in server.method_calls],
                             ["ehlo", "starttls", "ehlo", "has_extn", "login", "send_message"] * 2)
            self.assertEqual(server.starttls.call_count, 2)
            server.login.assert_called_with("u", "p")

    def test_gmail_rejects_implicit_ssl_or_wrong_port_before_connecting(self):
        invalid = dict(CFG, host="smtp.gmail.com", port=465, security="ssl")
        with mock.patch("modules.email_sender.smtplib.SMTP") as smtp, \
                mock.patch("modules.email_sender.smtplib.SMTP_SSL") as smtp_ssl:
            ok, error = email_sender.send_email(invalid, "admin@example.com", "test", "test")
        self.assertFalse(ok)
        self.assertIn("port 587 with STARTTLS", error)
        smtp.assert_not_called()
        smtp_ssl.assert_not_called()

    def test_tls_failure_reports_phase_without_credentials(self):
        private_password = "sensitive-app-password-token"
        cfg = dict(CFG, password=private_password)
        with mock.patch("modules.email_sender.smtplib.SMTP") as smtp:
            server = configure_smtp_mock(smtp)
            server.starttls.side_effect = email_sender.smtplib.SMTPServerDisconnected("closed")
            with self.assertLogs("modules.email_sender", level="ERROR") as captured:
                ok, info = email_sender.send_email(cfg, "student@example.com", "test", "test")
        self.assertFalse(ok)
        self.assertEqual(info, "TLS negotiation failed: SMTPServerDisconnected")
        self.assertIn("TLS negotiation", captured.output[0])
        self.assertNotIn(private_password, captured.output[0])

    def test_refused_recipient_is_not_marked_sent(self):
        with mock.patch("modules.email_sender.smtplib.SMTP") as smtp:
            server = configure_smtp_mock(smtp)
            server.send_message.return_value = {"student@example.com": (550, b"mailbox rejected")}
            ok, info = email_sender.send_email(CFG, "student@example.com", "test", "test")
        self.assertFalse(ok)
        self.assertEqual(info, "sending failed: SMTPRecipientsRefused")

    def test_smtp_failure_is_reported_not_raised(self):
        admin = generate_admin_notification(STUDENT, CASE, DEPTS, "High", [], [], "UC-1", "admin@test.com")
        with mock.patch("modules.email_sender.smtplib.SMTP", side_effect=OSError("no network")):
            res = email_sender.deliver(CFG, admin)
        self.assertFalse(res["sent"])
        self.assertEqual(res["status"], "failed")

    def test_department_notification_is_not_delivered(self):
        result = email_sender.deliver(CFG, {"kind": "department", "to": "dept@example.com"})
        self.assertEqual(result["status"], "not_configured")
        self.assertFalse(result["sent"])

    def test_environment_configuration_enables_notifications_by_default(self):
        values = {"SMTP_HOST": "smtp.test", "SMTP_PORT": "587", "SMTP_USERNAME": "u",
                  "SMTP_PASSWORD": "p", "SENDER_EMAIL": "sender@test.invalid"}
        with mock.patch.dict(os.environ, values, clear=True):
            cfg = email_sender.load_config()
        self.assertTrue(cfg["enabled"])
        self.assertEqual(cfg["admin_email"], "university.support.test@gmail.com")
        self.assertTrue(email_sender.is_configured(cfg))

    def test_incomplete_configuration_lists_exact_required_fields(self):
        cfg = dict(email_sender.DEFAULTS, enabled=True)
        self.assertEqual(email_sender.missing_smtp_fields(cfg), [
            "SMTP username", "SMTP password/app password", "Sender email address",
        ])
        self.assertFalse(email_sender.is_configured(cfg))

    def test_saving_smtp_settings_preserves_blank_password_and_other_env_values(self):
        path = os.path.join(tempfile.mkdtemp(), ".env")
        with open(path, "w", encoding="utf-8") as env_file:
            env_file.write("ADMIN_PASSWORD=keep-admin\nSMTP_HOST=old.smtp.test\nSMTP_PORT=587\n"
                           "SMTP_SECURITY=starttls\nSMTP_USERNAME=old-user\n"
                           "SMTP_PASSWORD=\"existing#secret=with spaces\"\nSENDER_EMAIL=old-sender@test.invalid\n"
                           "OTHER_SETTING=keep-this\n")
        with mock.patch("modules.email_sender.ENV_PATH", path), mock.patch.dict(os.environ, {}, clear=True):
            email_sender.save_smtp_config("new.smtp.test", 465, "ssl", "new-user", "", "new@test.invalid", True)
            cfg = email_sender.load_config()
        self.assertTrue(email_sender.is_configured(cfg))
        self.assertEqual(cfg["host"], "new.smtp.test")
        self.assertEqual(cfg["port"], 465)
        self.assertEqual(cfg["password"], "existing#secret=with spaces")
        with open(path, encoding="utf-8") as env_file:
            saved = env_file.read()
        self.assertIn("ADMIN_PASSWORD=keep-admin", saved)
        self.assertIn("OTHER_SETTING=keep-this", saved)

    def test_default_admin_recipient(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = email_sender.load_config()
        self.assertEqual(cfg["admin_email"], "university.support.test@gmail.com")

    def test_env_file_configuration_is_loaded(self):
        path = os.path.join(tempfile.mkdtemp(), ".env")
        with open(path, "w", encoding="utf-8") as env_file:
            env_file.write("SMTP_HOST=mail.test.invalid\nSMTP_PORT=587\nSMTP_USERNAME=test-user\n"
                           "SMTP_PASSWORD=test-password\nSENDER_EMAIL=sender@test.invalid\n")
        with mock.patch("modules.email_sender.ENV_PATH", path), mock.patch.dict(os.environ, {}, clear=True):
            cfg = email_sender.load_config()
        self.assertEqual(cfg["host"], "mail.test.invalid")
        self.assertEqual(cfg["admin_email"], "university.support.test@gmail.com")
        self.assertTrue(email_sender.is_configured(cfg))

    def test_saved_case_notifications_are_claimed_and_delivered_once(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        initialize_database(path)
        result = analyze_case("complaint", "financial", "fee_error", {}, "S1")
        priority = assess_priority(result.fired_rules)
        case = dict(CASE, case_number="UC-ONCE")
        emails = [dict(message, status="pending") for message in generate_notifications(
            STUDENT, case, DEPTS, "Low", [], [], "UC-ONCE", "admin@test.invalid")]
        save_case(path, STUDENT, case, {}, result, priority, emails, submission_key="once")
        with mock.patch("modules.email_sender.smtplib.SMTP") as smtp:
            server = configure_smtp_mock(smtp)
            server.send_message.return_value = {}
            statuses = deliver_pending_notifications(path, "UC-ONCE", CFG)
            self.assertEqual(deliver_pending_notifications(path, "UC-ONCE", CFG), [])
        self.assertEqual(len(statuses), 2)
        self.assertEqual(server.send_message.call_count, 2)
        self.assertEqual({call.args[0]["To"] for call in server.send_message.call_args_list},
                         {"student@example.com", "admin@test.com"})
        record = get_case(path, "UC-ONCE")
        self.assertEqual({email["status"] for email in record["emails"]}, {"sent"})
        self.assertIsNotNone(get_email_delivery_summary(path)["last_successful_delivery"])

    def test_delivery_failure_keeps_saved_case(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        initialize_database(path)
        result = analyze_case("complaint", "financial", "fee_error", {}, "S1")
        priority = assess_priority(result.fired_rules)
        case = dict(CASE, case_number="UC-FAILED")
        email = dict(generate_student_confirmation(STUDENT, case, DEPTS, "Low", [], [], "UC-FAILED"),
                     status="pending")
        save_case(path, STUDENT, case, {}, result, priority, [email], submission_key="failed")
        with mock.patch("modules.notifications.deliver",
                        return_value={"status": "failed", "sent": False, "error": "SMTP rejected message"}):
            deliver_pending_notifications(path, "UC-FAILED", CFG)
        record = get_case(path, "UC-FAILED")
        self.assertIsNotNone(record)
        self.assertEqual(record["emails"][0]["status"], "failed")
        self.assertNotIn("error", record["emails"][0])
        summary = get_email_delivery_summary(path)
        self.assertEqual(summary["recent_failures"][0]["status"], "failed")
        conn = sqlite3.connect(path)
        stored_error = conn.execute("SELECT error FROM email_logs").fetchone()[0]
        conn.close()
        self.assertEqual(stored_error, "SMTP rejected message")

    def test_failed_emails_can_be_requeued_and_delivered(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        initialize_database(path)
        result = analyze_case("complaint", "financial", "fee_error", {}, "S1")
        priority = assess_priority(result.fired_rules)
        case = dict(CASE, case_number="UC-RETRY")
        emails = [dict(message, status="failed") for message in generate_notifications(
            STUDENT, case, DEPTS, "Low", [], [], "UC-RETRY", "admin@test.invalid")]
        save_case(path, STUDENT, case, {}, result, priority, emails)
        self.assertEqual(requeue_failed_emails(path, "UC-RETRY"), 2)
        with mock.patch("modules.notifications.deliver",
                        return_value={"status": "sent", "sent": True}) as send:
            statuses = deliver_pending_notifications(path, "UC-RETRY", CFG)
        self.assertEqual(len(statuses), 2)
        self.assertEqual(send.call_count, 2)
        self.assertEqual({email["status"] for email in get_case(path, "UC-RETRY")["emails"]}, {"sent"})


class TestAdminOperations(unittest.TestCase):
    def test_admin_email_setting_survives_restart_and_status_update(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        initialize_database(path)
        save_admin_email(path, "university.support.test@gmail.com")
        initialize_database(path)  # re-seed must not overwrite admin edits
        self.assertEqual(get_admin_email(path, "other@example.com"), "university.support.test@gmail.com")
        r = analyze_case("complaint", "financial", "fee_error", {}, "S1")
        pr = assess_priority(r.fired_rules)
        emails = [dict(e, status="sent") for e in generate_notifications(
            STUDENT, CASE, DEPTS, pr["level"], [], [], "UC-9", get_admin_email(path, "default@test.invalid"))]
        save_case(path, STUDENT, dict(CASE, case_number="UC-9"), {}, r, pr, emails)
        update_case_status(path, "UC-9", "Resolved")
        rec = get_case(path, "UC-9")
        self.assertEqual(rec["status"], "Resolved")
        self.assertEqual(len(rec["emails"]), 3)
        status_emails = [email for email in rec["emails"] if "status updated" in email["subject"]]
        self.assertEqual(len(status_emails), 1)
        self.assertEqual(status_emails[0]["recipient"], STUDENT["email"])
        self.assertEqual(status_emails[0]["status"], "pending")
        self.assertEqual(sum(email["status"] == "sent" for email in rec["emails"]), 2)

    def test_status_changes_notify_student_once_for_each_supported_status(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        initialize_database(path)
        result = analyze_case("complaint", "financial", "fee_error", {}, "S1")
        priority = assess_priority(result.fired_rules)
        case = dict(CASE, case_number="UC-STATUS")
        save_case(path, STUDENT, case, {}, result, priority, [], submission_key="status")

        statuses = ["Pending", "Under Review", "In Progress", "Resolved", "Rejected"]
        previous = "Submitted"
        with mock.patch("modules.email_sender.smtplib.SMTP") as smtp:
            server = configure_smtp_mock(smtp)
            server.send_message.return_value = {}
            for index, status in enumerate(statuses):
                notes = "Please contact the office." if index == 2 else None
                change = update_case_status(path, "UC-STATUS", status, notes)
                self.assertTrue(change["changed"])
                self.assertEqual(change["previous_status"], previous)
                self.assertEqual(get_case(path, "UC-STATUS")["status"], status)
                deliver_pending_notifications(path, "UC-STATUS", CFG)

                unchanged = update_case_status(path, "UC-STATUS", status)
                self.assertFalse(unchanged["changed"])
                self.assertEqual(deliver_pending_notifications(path, "UC-STATUS", CFG), [])
                previous = status

        self.assertEqual(server.send_message.call_count, len(statuses))
        sent_messages = server.send_message.call_args_list
        self.assertTrue(all(call.args[0]["To"] == STUDENT["email"] for call in sent_messages))
        contents = [call.args[0].get_body(preferencelist=("plain",)).get_content()
                    for call in sent_messages]
        self.assertIn("Category: Financial", contents[0])
        self.assertIn("Previous status: Submitted", contents[0])
        self.assertIn("New status: Pending", contents[0])
        self.assertIn("Updated:", contents[0])
        self.assertIn("Please contact the office.", contents[2])

        record = get_case(path, "UC-STATUS")
        status_emails = [email for email in record["emails"] if "status updated" in email["subject"]]
        self.assertEqual(len(status_emails), len(statuses))
        self.assertTrue(all(email["status"] == "sent" for email in status_emails))

    def test_failed_status_notification_is_recorded_and_retryable(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        initialize_database(path)
        result = analyze_case("complaint", "financial", "fee_error", {}, "S1")
        save_case(path, STUDENT, dict(CASE, case_number="UC-STATUS-RETRY"), {}, result,
                  assess_priority(result.fired_rules), [], submission_key="status-retry")

        update_case_status(path, "UC-STATUS-RETRY", "Under Review")
        with mock.patch("modules.notifications.deliver", side_effect=RuntimeError("SMTP unavailable")):
            with self.assertLogs("modules.notifications", level="ERROR"):
                deliver_pending_notifications(path, "UC-STATUS-RETRY", CFG)

        record = get_case(path, "UC-STATUS-RETRY")
        self.assertEqual(record["status"], "Under Review")
        status_email = next(email for email in record["emails"] if "status updated" in email["subject"])
        self.assertEqual(status_email["status"], "failed")
        self.assertEqual(requeue_failed_emails(path, "UC-STATUS-RETRY"), 1)

        with mock.patch("modules.notifications.deliver",
                        return_value={"status": "sent", "sent": True}) as send:
            delivery = deliver_pending_notifications(path, "UC-STATUS-RETRY", CFG)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(delivery, [{"kind": "student", "status": "sent"}])
        self.assertEqual(get_case(path, "UC-STATUS-RETRY")["status"], "Under Review")

    def test_every_case_type_notifies_student_on_status_change(self):
        """Complaints, inquiries and requests all queue a student e-mail with matching wording."""
        samples = [("complaint", "financial", "fee_error", "complaint"),
                   ("inquiry", "admissions", "requirements", "inquiry"),
                   ("request", "certificate", "transcript", "request")]
        for case_type, category, subcategory, word in samples:
            with self.subTest(case_type=case_type):
                path = os.path.join(tempfile.mkdtemp(), "t.db")
                initialize_database(path)
                number = f"UC-{word.upper()}"
                case = dict(CASE, case_type=case_type, category=category, subcategory=subcategory,
                            case_number=number)
                result = analyze_case(case_type, category, subcategory, {}, "S1")
                save_case(path, STUDENT, case, {}, result, assess_priority(result.fired_rules), [],
                          submission_key=word)

                change = update_case_status(path, number, "Under Review", "We are checking it.")

                self.assertTrue(change["changed"])
                self.assertTrue(change["notification_queued"])
                email = get_case(path, number)["emails"][0]
                self.assertEqual(email["recipient"], STUDENT["email"])
                self.assertEqual(email["kind"], "student")
                self.assertEqual(email["subject"], f"{word.capitalize()} {number} status updated to Under Review")
                self.assertIn(f"The status of your {word} (reference {number})", email["body"])
                self.assertIn("We are checking it.", email["body"])

    def test_status_email_delivery_targets_only_the_queued_status_message(self):
        """A stale pending confirmation must not be delivered (or reported) instead of the status e-mail."""
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        initialize_database(path)
        result = analyze_case("inquiry", "admissions", "requirements", {}, "S1")
        case = dict(CASE, case_type="inquiry", category="admissions", subcategory="requirements",
                    case_number="UC-TARGET")
        old_confirmation = dict(generate_student_confirmation(
            STUDENT, dict(case, case_type_label="Inquiry", category_label="Admissions",
                          subcategory_label="Admission requirements"),
            DEPTS, "Low", [], [], "UC-TARGET"), status="pending")
        save_case(path, STUDENT, case, {}, result, assess_priority(result.fired_rules), [old_confirmation],
                  submission_key="target")
        change = update_case_status(path, "UC-TARGET", "Resolved")

        with mock.patch("modules.notifications.deliver",
                        return_value={"status": "sent", "sent": True}) as send:
            delivery = deliver_pending_notifications(path, "UC-TARGET", CFG, email_ids=[change["notification_id"]])

        self.assertEqual(send.call_count, 1)
        self.assertIn("status updated", send.call_args.args[1]["subject"])
        self.assertEqual(delivery, [{"kind": "student", "status": "sent"}])
        statuses = {email["subject"]: email["status"] for email in get_case(path, "UC-TARGET")["emails"]}
        self.assertEqual(statuses["Case UC-TARGET submitted successfully"], "pending")
        self.assertEqual(deliver_pending_notifications(path, "UC-TARGET", CFG, email_ids=[]), [])


class TestTheme(unittest.TestCase):
    def test_streamlit_config_matches_active_palette(self):
        from modules.theme import ACTIVE
        config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   ".streamlit", "config.toml")
        with open(config_path, encoding="utf-8") as config_file:
            config = config_file.read().lower()
        self.assertIn(f'primarycolor = "{ACTIVE["primary"]}"', config)
        self.assertIn(f'backgroundcolor = "{ACTIVE["page_bg"]}"', config)

    def test_css_and_email_use_the_active_palette(self):
        from modules.theme import ACTIVE, build_css
        css = build_css()
        for key in ("primary", "page_bg", "text_main"):
            self.assertIn(ACTIVE[key], css)
        message = generate_student_confirmation(
            STUDENT, dict(CASE, case_type_label="Complaint", category_label="Financial",
                          subcategory_label="Fee"), DEPTS, "Low", [], [], "UC-T")
        self.assertIn(ACTIVE["primary"], message["html_body"])

    def test_every_preset_has_the_same_keys(self):
        from modules.theme import PRESETS
        keys = [set(palette) for palette in PRESETS.values()]
        self.assertTrue(all(k == keys[0] for k in keys))


if __name__ == "__main__":
    unittest.main(verbosity=2)
