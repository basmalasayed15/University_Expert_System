# University Complaint & Inquiry Routing System

A university case-submission and routing application built with Python, Streamlit, and SQLite. Students submit complaints, inquiries, or requests; the system assigns departments and priority using a transparent forward-chaining expert system.

## Features

- Guided submission form for student details, case category, structured questions, and a description.
- Automatic department assignment and Low/Medium/High priority assessment.
- Three answer states for yes/no questions: **Yes**, **No**, and **Not Sure**. An unsure answer is recorded as missing information; it is not interpreted as Yes or No.
- Case tracking by reference number or student ID.
- Administration pages for reviewing cases, updating status, configuring one administration email address, and viewing plain-language routing guidance.
- One student confirmation and one administration notification after a case is saved.
- An immediate student email after every status change made from Admin → Cases, for complaints, inquiries and requests alike, including the previous and new status and any note intended for the student.
- Branded HTML email with a plain-text fallback, persisted delivery outcomes, and idempotent submission handling.
- An Admin delivery dashboard showing automatic notification state, SMTP configuration completeness, last successful send, and recent failures without exposing SMTP credentials or technical error details.

## Complaint questions

Each complaint category asks no more than three decision questions. The form still collects the student's contact details, category, and written description for processing.

| Complaint category | Questions |
| --- | --- |
| Financial | Have you paid the fee in question?; Can you provide proof of payment?; Is a registration or payment deadline within the next 7 days? |
| Registration | Is a registration or payment deadline within the next 7 days?; Do you need action within the next 48 hours? |
| Academic | Have you contacted the relevant instructor or office?; Does this concern serious misconduct, harassment, discrimination, or abuse?; Do you need action within the next 48 hours? |
| Examination | Is the affected exam within the next 7 days?; Are you in your final semester?; Do you need action within the next 48 hours? |
| Technical | Are you unable to log in to the affected account?; Does this prevent you from accessing an exam or assessment?; Do you need action within the next 48 hours? |
| Student Services | Does this involve a campus safety concern?; Do you need action within the next 48 hours? |
| Other / Not Sure | No decision questions; the written description is sent for manual review. |

Inquiry and request categories also remain within the same three-question maximum:

- **Inquiry:** Admissions, Academic, Examination, Technical, and Student Services each ask whether action is needed within 48 hours; Financial also asks whether a scholarship or financial aid is involved; Other asks no decision questions.
- **Request:** Certificate asks the preferred delivery method, whether an outstanding balance appears, and whether action is urgent; Academic asks whether the student is in the final semester and whether action is urgent; Financial asks about an outstanding balance and urgency; Technical asks about exam access and urgency; Other asks no decision questions.

Yes/no questions always show **Yes**, **No**, and **Not Sure**. Not Sure adds a missing-information fact and cannot satisfy either a Yes or No rule.

## Requirements and startup

Python 3.9 or later is recommended.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

The SQLite database is created in `data/university_cases.db` at startup. Existing databases are updated additively, preserving submitted cases and department email edits. To run the application tests:

```bash
python -m unittest tests.test_cases -v
```

## Changing the interface colors

All colors live in one place: `modules/theme.py`. Pick a preset by changing `ACTIVE_NAME` (`teal`, `indigo` or `burgundy`) or edit the hex values of a preset. Then copy the same primary color (and page background) into `.streamlit/config.toml`, because Streamlit's own widgets read the theme from that file. The unit tests fail if the two files disagree. The HTML emails use the same palette.

## Email setup

1. Copy `.env.example` to `.env` in the project directory if you want to configure SMTP before opening the app.
2. Or, in Admin → Email notifications, enter SMTP Host, SMTP Port, SMTP Security, SMTP Username, SMTP Password/app password, Sender Email Address, and enable notifications. Saving from the UI updates `.env` with restrictive file permissions; a blank password field preserves the existing saved password.
3. Use `starttls` for the common port 587 setup or `ssl` for implicit TLS (commonly port 465). `none` is available only for a trusted local mail relay.
4. Set a private `ADMIN_PASSWORD` before exposing the administration page.
5. In Admin → Email notifications, set the single Administration Email Address. It defaults to `university.support.test@gmail.com`; the saved address is stored in the local SQLite database.

SMTP values supplied by the process environment take precedence over `.env`. Credentials are not stored in the database or displayed in the application; `.env` is excluded from version control.

Email is enabled by default. When SMTP settings are incomplete or delivery fails, the case remains saved and each message's delivery status is recorded. Admin → Cases provides a retry action for failed notifications. Status changes and their queued student emails are saved together, the email is sent right after the admin presses **Update status**, and saving an unchanged status does not send another email. Administration messages go only to the configured administration address; student notifications go to the address entered in the complaint form. Department email addresses are not used as notification recipients.

## How the routing works

The question answers and selected case type/category form the initial facts. The forward-chaining engine checks 43 concise IF-THEN rules, adds conclusions such as a department, action, or priority, and repeats until no more rules apply. The rule count is unchanged; two rules were updated to use the shorter questionnaire. If the student chooses **Not Sure**, the engine stores a missing-information fact instead of a yes/no fact; a rule requiring `question=yes` or `question=no` therefore cannot fire from that answer. Cases without a matching department go to Student Services for manual review.

The case and its two notification messages are saved together in one database transaction. Only after that succeeds does the application claim queued notifications and contact the SMTP server. A unique submission key and persisted delivery states prevent page reruns from sending a second copy. SMTP failures cannot roll back or invalidate a saved case.

## Testing the changes

- Run the unit test command above. Tests cover all three structured answer states, validation, routing, database compatibility, post-save notification queuing, repeat-submission prevention, and SMTP behavior using a mocked SMTP server.
- For an end-to-end email test, set `.env` with working SMTP credentials. In Admin → Email notifications, set the administration address to `university.support.test@gmail.com`; submit a test complaint using a student mailbox you control. Confirm receipt of one administration message and one student confirmation, then review their statuses in Admin → Cases.
- In Admin → Cases, select a complaint, choose a different status, optionally enter a note intended for the student, and select **Update status**. Confirm that the status is saved and one status-update email is sent to the student's registered address. Save the same status again to confirm no duplicate is sent. If delivery fails, the notification appears as failed and can be retried from the same case.
- Check that tracking a case and reviewing department routing still work from the UI.

## Project map

- `app.py` — Streamlit student wizard and administration interface.
- `knowledge_base/` — case categories, questions, departments, and routing rules.
- `inference_engine/` — working memory, forward chaining, and routing explanations.
- `database/` — SQLite schema, additive migration, and parameterized persistence operations.
- `modules/` — priority assessment, email content, SMTP configuration/delivery, notification workflow, and the shared color theme (`theme.py`).
- `tests/` — inference, persistence, and email workflow tests.

## Supplemental documentation

The original `DISCUSSION_GUIDE.md`, `PROGRESS.md`, and `REPORT.md` files were not available during packaging. They are not required to install or run the application and are intentionally omitted rather than recreated.
