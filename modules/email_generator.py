"""Builds administration notifications and student confirmations."""
from html import escape

from modules.theme import ACTIVE as THEME


def _details(student, case, priority, answers_display, missing_info, case_number):
    lines = [
        f"Case number : {case_number}",
        f"Submitted   : {case.get('submitted_at', 'Not available')}",
        f"Priority    : {priority}",
        f"Type        : {case['case_type_label']}",
        f"Category    : {case['category_label']} / {case['subcategory_label']}", "",
        "Student details",
        f"  Name   : {student['full_name']}",
        f"  ID     : {student.get('student_number') or 'NOT PROVIDED'}",
        f"  E-mail : {student['email']}", "",
        "Description:", f"  {case['description']}", "",
    ]
    if answers_display:
        lines.append("Answers to questions:")
        lines += [f"  - {q}: {a}" for q, a in answers_display]
        lines.append("")
    if missing_info:
        lines.append("Missing information: " + ", ".join(missing_info))
        lines.append("")
    return lines


def _html_email(title, introduction, case_number, details, sections=()):
    rows = "".join(
        "<tr>"
        f"<th style=\"padding:10px 12px;text-align:left;vertical-align:top;color:{THEME['text_muted']};"
        f"border-bottom:1px solid {THEME['border']};width:34%\">{escape(str(label))}</th>"
        f"<td style=\"padding:10px 12px;color:{THEME['text_main']};border-bottom:1px solid {THEME['border']}\">"
        f"{escape(str(value))}</td>"
        "</tr>"
        for label, value in details
    )
    section_html = []
    for heading, content in sections:
        if isinstance(content, (list, tuple)):
            body = "<ul style=\"margin:8px 0;padding-left:22px\">" + "".join(
                f"<li style=\"padding:3px 0\">{escape(str(item))}</li>" for item in content
            ) + "</ul>"
        else:
            body = (f"<p style=\"margin:8px 0;white-space:pre-wrap\">"
                    f"{escape(str(content))}</p>")
        section_html.append(
            f"<h3 style=\"margin:20px 0 6px;color:{THEME['heading_2']};font-size:16px\">{escape(str(heading))}</h3>{body}"
        )
    return f"""<!doctype html>
<html lang="en">
  <body style="margin:0;padding:24px;background:{THEME['page_bg']};font-family:Arial,Helvetica,sans-serif;color:{THEME['text_main']}">
    <div style="max-width:640px;margin:0 auto;background:{THEME['panel_bg']};border:1px solid {THEME['border']};border-radius:12px;overflow:hidden">
      <div style="padding:20px 26px;background:{THEME['primary_soft']};border-bottom:1px solid {THEME['border']}">
        <p style="margin:0;color:{THEME['primary']};font-size:13px;font-weight:bold;letter-spacing:.04em">UNIVERSITY SUPPORT SYSTEM</p>
        <h1 style="margin:10px 0 0;color:{THEME['heading_1']};font-size:23px">{escape(title)}</h1>
      </div>
      <div style="padding:22px 26px">
        <p style="margin:0 0 16px;line-height:1.55">{escape(introduction)}</p>
        <p style="margin:0 0 18px;padding:12px 14px;background:{THEME['page_bg']};border-radius:8px">
          <strong style="color:{THEME['heading_2']}">Reference number</strong><br>
          <span style="font-size:19px;font-weight:bold">{escape(str(case_number))}</span>
        </p>
        <table role="presentation" style="width:100%;border-collapse:collapse;font-size:14px">{rows}</table>
        {''.join(section_html)}
      </div>
      <div style="padding:14px 26px;background:{THEME['page_bg']};color:{THEME['text_muted']};font-size:12px">
        University Support System
      </div>
    </div>
  </body>
</html>"""


def generate_student_confirmation(student, case, departments, priority, answers_display, missing_info, case_number):
    """Confirmation e-mail telling the student that the case was registered successfully."""
    names = [d["name"] for d in departments]
    category = f"{case['category_label']} / {case['subcategory_label']}"
    lines = [f"Dear {student['full_name']},", "",
             f"Your {case['case_type_label'].lower()} was submitted successfully.", "",
             f"Reference number: {case_number}",
             f"Submitted: {case.get('submitted_at', 'Not available')}",
             f"Category: {category}",
             f"Summary: {case['description']}", "",
             f"Responsible department(s): {', '.join(names)}", "",
             "Please keep your reference number for follow-up. The responsible department(s) "
             "will contact you if more information is needed.", "", "Regards,", "University Support Team"]
    return {"kind": "student", "department": None, "to": student["email"],
            "subject": f"Case {case_number} submitted successfully",
            "body": "\n".join(lines),
            "html_body": _html_email(
                "Your case has been submitted",
                f"Hello {student['full_name']}, we have successfully received your {case['case_type_label'].lower()}.",
                case_number,
                [("Category", category), ("Submitted", case.get("submitted_at", "Not available")),
                 ("Priority", priority), ("Responsible departments", ", ".join(names) or "Manual review")],
                [("Summary", case["description"]),
                 ("What happens next", "Please keep this reference number for follow-up. The responsible "
                  "department(s) will contact you if more information is needed.")])}


CASE_TYPE_WORDS = {"complaint": "complaint", "inquiry": "inquiry", "request": "request"}


def generate_status_update(student_name, recipient, case_number, category, previous_status, new_status,
                           updated_at, notes=None, case_type="complaint"):
    """Create a student-facing notification for a saved case status change (any case type)."""
    word = CASE_TYPE_WORDS.get(case_type, "case")
    greeting = f"Dear {student_name}," if student_name else "Hello,"
    lines = [
        greeting, "",
        f"The status of your {word} (reference {case_number}) has been updated.",
        f"Category: {category}",
        f"Previous status: {previous_status}",
        f"New status: {new_status}",
        f"Updated: {updated_at}",
    ]
    sections = []
    if notes and notes.strip():
        lines += ["", "Note from the administrator:", notes.strip()]
        sections.append(("Note from the administrator", notes.strip()))
    lines += ["", "Regards,", "University Support Team"]
    details = [
        ("Category", category),
        ("Previous status", previous_status),
        ("New status", new_status),
        ("Updated", updated_at),
    ]
    return {
        "kind": "student",
        "department": None,
        "to": recipient,
        "subject": f"{word.capitalize()} {case_number} status updated to {new_status}",
        "body": "\n".join(lines),
        "html_body": _html_email(
            f"Your {word} status has changed",
            f"{greeting} The status of your {word} has been updated.",
            case_number,
            details,
            sections,
        ),
    }


def generate_admin_notification(student, case, departments, priority, answers_display, missing_info, case_number,
                                admin_email):
    """Create one administration notification containing all routing and case details."""
    names = [department["name"] for department in departments]
    lines = [f"Dear Administration,", "",
             f"A new {case['case_type_label'].lower()} has been submitted.", ""]
    lines += _details(student, case, priority, answers_display, missing_info, case_number)
    lines += ["Assigned department(s): " + (", ".join(names) if names else "Manual review"), "",
              "Please review and process this case according to university procedures.", "",
              "Regards,", "University Support System"]
    details = [
        ("Type", case["case_type_label"]),
        ("Category", f"{case['category_label']} / {case['subcategory_label']}"),
        ("Priority", priority),
        ("Submitted", case.get("submitted_at", "Not available")),
        ("Student", student["full_name"]),
        ("Student ID", student.get("student_number") or "Not provided"),
        ("Student email", student["email"]),
        ("Assigned departments", ", ".join(names) or "Manual review"),
    ]
    sections = [("Case description", case["description"])]
    if answers_display:
        sections.append(("Student answers", [f"{question}: {answer}" for question, answer in answers_display]))
    if missing_info:
        sections.append(("Information to confirm", missing_info))
    return {"kind": "admin", "department": None, "to": admin_email,
            "subject": f"New case {case_number} - {case['category_label']} ({priority} priority)",
            "body": "\n".join(lines),
            "html_body": _html_email(
                "New case requires attention",
                f"A new {case['case_type_label'].lower()} has been submitted and requires review.",
                case_number, details, sections)}


def generate_notifications(student, case, departments, priority, answers_display, missing_info, case_number,
                           admin_email):
    """Create exactly one student confirmation and one administration notification."""
    return [
        generate_student_confirmation(student, case, departments, priority, answers_display, missing_info, case_number),
        generate_admin_notification(student, case, departments, priority, answers_display, missing_info, case_number,
                                    admin_email),
    ]
