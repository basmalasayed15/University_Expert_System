"""Structured IF-THEN rule base.

Fact syntax (strings):  key=value
Condition operators:    key=value        exact match
                        key=a|b|c        any of the values
                        key=*            key has any value
                        key!=value       key known and different from value
Conclusions are new facts (department=..., priority=..., issue=..., action=...).
Rules chain: rules that derive 'issue=...' feed rules that derive departments.
"""
from dataclasses import dataclass, field
from typing import List

ADM, SAF, ACA = "Admissions & Registration", "Student Affairs", "Academic Affairs"
EXM, FIN, ITS, SSV = "Examinations & Assessment", "Financial Affairs", "IT & Technical Support", "Student Services"


@dataclass
class Rule:
    id: str
    name: str
    conditions: List[str]
    conclusions: List[str]
    explanation: str
    salience: int = 0  # higher fires first within a cycle


def R(id, name, conds, concs, expl, salience=0):
    return Rule(id, name, conds, concs, expl, salience)


CF, CR = "case_type=complaint", "case_type=request"
RULES = [
    # ---- Financial complaints (level 1: derive issues) ----
    R("R01", "Verified payment missing", [CF, "category=financial", "subcategory=payment_not_reflected", "paid_fee=yes", "has_receipt=yes"],
      ["issue=verified_payment_missing"], "The student paid and has proof, but the payment does not appear in the system."),
    R("R02", "Unverified payment claim", [CF, "category=financial", "subcategory=payment_not_reflected", "paid_fee=yes", "has_receipt=no"],
      ["issue=unverified_payment", "action=Ask the student to provide proof of payment (receipt or bank slip)"],
      "A payment is claimed but no proof exists, so proof must be requested first."),
    R("R03", "Fee amount dispute", [CF, "category=financial", "subcategory=fee_error"], ["issue=fee_amount_dispute"],
      "The student disputes the amount charged."),
    R("R04", "Refund delay", [CF, "category=financial", "subcategory=refund_delay"], ["issue=refund_delay", "priority=medium"],
      "Refund delays affect the student's finances, so priority is raised to Medium."),
    R("R05", "Payment problem near deadline", ["issue=verified_payment_missing", "deadline_soon=yes"],
      ["issue=financial_registration_hold", "priority=high"],
      "A verified missing payment near a registration or payment deadline creates a high-priority registration risk."),
    # ---- Financial routing (level 2) ----
    R("R06", "Financial issues go to Financial Affairs",
      ["issue=verified_payment_missing|unverified_payment|fee_amount_dispute|refund_delay"], ["department=" + FIN],
      "Payment, fee and refund issues are handled by Financial Affairs."),
    R("R07", "Financial hold needs registration release", ["issue=financial_registration_hold"],
      ["department=" + ADM, "action=Lift the registration hold once Financial Affairs confirms the payment"],
      "Registration must release the hold after Finance confirms, so a second department is involved."),
    # ---- Registration ----
    R("R08", "Registration problem", [CF, "category=registration", "subcategory=course_registration_failed|record_error"],
      ["issue=registration_problem"], "The student has a course registration or record problem."),
    R("R09", "Registration problems go to Admissions & Registration", ["issue=registration_problem"], ["department=" + ADM],
      "Registration and student records are managed by Admissions & Registration."),
    R("R10", "Registration problem near deadline", ["issue=registration_problem", "deadline_soon=yes"],
      ["priority=high", "department=" + ACA, "action=Ask the academic advisor to approve late registration if needed"],
      "A deadline within 7 days makes this urgent, and academic approval may be required."),
    # ---- Academic ----
    R("R11", "Grade dispute after contacting instructor", [CF, "category=academic", "subcategory=grade_dispute", "prior_contact=yes"],
      ["issue=formal_grade_appeal", "priority=medium"], "The student already tried informal resolution, so a formal appeal is appropriate."),
    R("R12", "Formal appeal routing", ["issue=formal_grade_appeal"], ["department=" + ACA, "department=" + EXM],
      "Grade appeals involve Academic Affairs (policy) and Examinations (grade records)."),
    R("R13", "Grade dispute without prior contact", [CF, "category=academic", "subcategory=grade_dispute", "prior_contact=no"],
      ["department=" + ACA, "action=Advise the student to contact the instructor first"],
      "Regulations require informal resolution with the instructor before a formal appeal."),
    R("R14", "Serious misconduct complaint", [CF, "category=academic", "subcategory=instructor_issue", "instructor_conduct=yes"],
      ["issue=serious_misconduct"], "The complaint involves serious misconduct by an instructor."),
    R("R15", "Misconduct routing", ["issue=serious_misconduct"], ["department=" + SAF, "department=" + ACA, "priority=high"],
      "Misconduct is handled by Student Affairs together with Academic Affairs and is High priority."),
    R("R16", "Ordinary instructor issue", [CF, "category=academic", "subcategory=instructor_issue", "instructor_conduct=no"],
      ["department=" + ACA, "priority=medium"], "A non-misconduct instructor issue is handled by Academic Affairs."),
    # ---- Examinations ----
    R("R17", "Examination problem", [CF, "category=examination"], ["issue=exam_problem"], "The student reports an examination problem."),
    R("R18", "Exam problems go to Examinations", ["issue=exam_problem"], ["department=" + EXM],
      "Examination problems are handled by Examinations & Assessment."),
    R("R19", "Exam within one week", ["issue=exam_problem", "exam_within_week=yes"], ["priority=high"],
      "An exam in the next 7 days leaves little time, so priority is High."),
    R("R20", "Missing grade for graduating student", [CF, "category=examination", "subcategory=grade_missing", "graduating_semester=yes"],
      ["priority=high", "department=" + ACA], "A missing grade can delay graduation, so Academic Affairs is added and priority is High."),
    # ---- Technical ----
    R("R21", "Technical problem", [CF, "category=technical"], ["issue=technical_problem"], "The student reports a technical problem."),
    R("R22", "Technical problems go to IT", ["issue=technical_problem"], ["department=" + ITS],
      "Accounts, portal and LMS problems are handled by IT & Technical Support."),
    R("R23", "Login failure during exam", ["issue=technical_problem", "cannot_login=yes", "during_exam_period=yes"],
      ["issue=exam_access_blocked", "priority=high"], "Not being able to log in during an exam is critical."),
    R("R24", "Exam access blocked routing", ["issue=exam_access_blocked"],
      ["department=" + EXM, "action=Notify the exam office so the student is not penalised"],
      "The exam office must know about the access problem, so a second department is involved."),
    R("R25", "Suggest self-service reset", ["issue=technical_problem", "cannot_login=yes"],
      ["action=Suggest using the self-service password reset first"], "A password reset often solves login problems immediately."),
    # ---- Student services ----
    R("R26", "Service complaint", [CF, "category=services"], ["issue=service_complaint"], "The student complains about a campus service."),
    R("R27", "Service complaints go to Student Services", ["issue=service_complaint"], ["department=" + SSV],
      "Facilities, library and campus services belong to Student Services."),
    R("R28", "Safety concern", ["issue=service_complaint", "safety_concern=yes"], ["department=" + SAF, "priority=high"],
      "Safety concerns require Student Affairs involvement and High priority."),
    # ---- Certificates and requests ----
    R("R29", "Certificate request", [CR, "category=certificate"], ["issue=certificate_request"], "The student requests an official document."),
    R("R30", "Certificates issued by Registration", ["issue=certificate_request"],
      ["department=" + ADM, "action=Prepare the document and deliver it by the chosen method"],
      "Official documents are issued by Admissions & Registration."),
    R("R31", "Financial clearance needed", ["issue=certificate_request", "shows_unpaid=yes"],
      ["issue=clearance_hold", "department=" + FIN, "action=Financial clearance is required before the document is issued"],
      "An outstanding balance blocks certificate issuing until Financial Affairs clears it."),
    R("R32", "Graduation certificate", ["issue=certificate_request", "subcategory=graduation_certificate"], ["department=" + ACA],
      "Graduation certificates need academic verification of completed requirements."),
    # ---- Inquiries and other requests ----
    R("R33", "Admissions inquiry", ["case_type=inquiry", "category=admissions"], ["department=" + ADM], "Admission questions are answered by Admissions & Registration."),
    R("R34", "Financial inquiry or request", ["case_type=inquiry|request", "category=financial"], ["department=" + FIN],
      "Fee, payment plan and refund topics belong to Financial Affairs."),
    R("R35", "Scholarship matter", ["case_type=inquiry", "category=financial", "scholarship_involved=yes"], ["department=" + SAF],
      "Scholarships are administered with Student Affairs."),
    R("R36", "Academic inquiry or request", ["case_type=inquiry|request", "category=academic"], ["department=" + ACA],
      "Course and program topics belong to Academic Affairs."),
    R("R37", "Examination inquiry", ["case_type=inquiry", "category=examination"], ["department=" + EXM], "Exam questions are answered by Examinations & Assessment."),
    R("R38", "Technical inquiry or request", ["case_type=inquiry|request", "category=technical"], ["department=" + ITS],
      "System and account topics belong to IT & Technical Support."),
    R("R39", "Services inquiry", ["case_type=inquiry", "category=services"], ["department=" + SSV], "General information is provided by Student Services."),
    # ---- Cross-cutting rules ----
    R("R40", "Urgent case", ["urgent=yes"], ["priority=high", "action=Mark case as urgent (respond within 48 hours)"],
      "The student states the case needs action within 48 hours."),
    R("R41", "Missing information", ["missing=*"], ["needs_more_info=true", "action=Ask the student for the missing information"],
      "Required information is missing or answered 'Not Sure', so the case is flagged for follow-up."),
    R("R42", "Missing student ID", ["missing=student_id"], ["action=Verify the student's identity (no student ID given)"],
      "Without a student ID the identity must be verified manually."),
    R("R43", "Fallback for unclassified cases", ["unclassified=true"],
      ["department=" + SSV, "action=Manual review: the case could not be classified automatically"],
      "No rule produced a department, so the case goes to Student Services for manual review."),
]
