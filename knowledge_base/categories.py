"""Case types, categories, subcategories and predefined questions."""

CASE_TYPES = {"complaint": "Complaint", "inquiry": "Inquiry", "request": "Request"}

YN = ["yes", "no", "not_sure"]

# question_key -> {text, options}. The key becomes a fact key in Working Memory.
QUESTIONS = {
    "paid_fee": {"text": "Have you paid the fee in question?", "options": YN},
    "has_receipt": {"text": "Can you provide proof of payment?", "options": YN},
    "shows_unpaid": {"text": "Does your account show an outstanding balance?", "options": YN},
    "deadline_soon": {"text": "Is a registration or payment deadline within the next 7 days?", "options": YN},
    "prior_contact": {"text": "Have you contacted the relevant instructor or office?", "options": YN},
    "instructor_conduct": {"text": "Does this concern serious misconduct, harassment, discrimination, or abuse?", "options": YN},
    "graduating_semester": {"text": "Are you in your final semester?", "options": YN},
    "exam_within_week": {"text": "Is the affected exam within the next 7 days?", "options": YN},
    "cannot_login": {"text": "Are you unable to log in to the affected account?", "options": YN},
    "during_exam_period": {"text": "Does this prevent you from accessing an exam or assessment?", "options": YN},
    "safety_concern": {"text": "Does this involve a campus safety concern?", "options": YN},
    "scholarship_involved": {"text": "Is a scholarship or financial aid involved?", "options": YN},
    "urgent": {"text": "Do you need action within the next 48 hours?", "options": YN},
    "delivery_method": {"text": "How would you like to receive the document?", "options": ["email", "pickup", "not_sure"]},
}


def _cat(label, subs, questions=(), required=()):
    return {"label": label, "subcategories": subs, "questions": list(questions), "required": list(required)}


OTHER = _cat("Other / Not sure", {"unspecified": "Not sure / other"})

CATEGORIES = {
    "complaint": {
        "financial": _cat("Financial", {"fee_error": "Incorrect tuition/fee amount",
                                        "payment_not_reflected": "Payment not reflected",
                                        "refund_delay": "Refund delay"},
                          ["paid_fee", "has_receipt", "deadline_soon"],
                          ["paid_fee", "has_receipt"]),
        "registration": _cat("Registration", {"course_registration_failed": "Course registration failed",
                                              "record_error": "Error in student record"},
                             ["deadline_soon", "urgent"], ["deadline_soon"]),
        "academic": _cat("Academic", {"grade_dispute": "Grade dispute", "instructor_issue": "Instructor issue"},
                         ["prior_contact", "instructor_conduct", "urgent"], ["prior_contact"]),
        "examination": _cat("Examination", {"exam_schedule_conflict": "Exam schedule conflict",
                                            "grade_missing": "Missing / incorrect grade"},
                            ["exam_within_week", "graduating_semester", "urgent"], ["exam_within_week"]),
        "technical": _cat("Technical", {"portal_login": "Student portal login", "lms_access": "LMS / e-learning access"},
                          ["cannot_login", "during_exam_period", "urgent"], ["cannot_login"]),
        "services": _cat("Student Services", {"facilities": "Facilities", "library": "Library", "campus_safety": "Campus safety"},
                         ["safety_concern", "urgent"], ["safety_concern"]),
        "other": OTHER,
    },
    "inquiry": {
        "admissions": _cat("Admissions", {"requirements": "Admission requirements", "deadlines": "Deadlines"}, ["urgent"]),
        "financial": _cat("Financial", {"fee_schedule": "Fee schedule", "scholarship": "Scholarships"},
                          ["scholarship_involved", "urgent"]),
        "academic": _cat("Academic", {"course_info": "Course information", "regulations": "Academic regulations"}, ["urgent"]),
        "examination": _cat("Examination", {"exam_schedule_info": "Exam schedule", "grading_policy": "Grading policy"}, ["urgent"]),
        "technical": _cat("Technical", {"account_info": "Accounts and systems"}, ["urgent"]),
        "services": _cat("Student Services", {"general_info": "General information"}, ["urgent"]),
        "other": OTHER,
    },
    "request": {
        "certificate": _cat("Certificate / Document", {"enrollment_certificate": "Enrollment certificate",
                                                        "transcript": "Official transcript",
                                                        "graduation_certificate": "Graduation certificate"},
                            ["delivery_method", "shows_unpaid", "urgent"], ["delivery_method"]),
        "academic": _cat("Academic", {"course_withdrawal": "Course withdrawal", "program_change": "Program change"},
                         ["graduating_semester", "urgent"]),
        "financial": _cat("Financial", {"payment_plan": "Payment plan", "refund_request": "Refund request"},
                          ["shows_unpaid", "urgent"]),
        "technical": _cat("Technical", {"account_reset": "Account reset", "software_access": "Software access"},
                          ["during_exam_period", "urgent"]),
        "other": OTHER,
    },
}


def get_category(case_type, category):
    return CATEGORIES[case_type][category]


def required_info(case_type, category):
    """Facts the engine needs; student_id is always needed to process a case."""
    return ["student_id"] + get_category(case_type, category)["required"]


def validate_answers(case_type, category, answers):
    """Reject answers outside the selected category's published question options."""
    allowed_questions = set(get_category(case_type, category)["questions"])
    for key, value in (answers or {}).items():
        if key not in allowed_questions:
            raise ValueError(f"Question {key!r} is not part of this category.")
        if value not in QUESTIONS[key]["options"]:
            raise ValueError(f"Answer for {key!r} is not one of the available choices.")
