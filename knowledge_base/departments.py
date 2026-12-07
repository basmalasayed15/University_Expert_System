"""Configurable (fictional) university departments."""

DEPARTMENTS = [
    {"code": "ADM", "name": "Admissions & Registration", "email": "admissions@university.example",
     "description": "Admission, course registration, student records, official certificates."},
    {"code": "SAF", "name": "Student Affairs", "email": "student.affairs@university.example",
     "description": "Student conduct, welfare, scholarships and activities."},
    {"code": "ACA", "name": "Academic Affairs", "email": "academic.affairs@university.example",
     "description": "Courses, instructors, academic regulations, programs."},
    {"code": "EXM", "name": "Examinations & Assessment", "email": "exams@university.example",
     "description": "Exam schedules, grades, grade reviews and appeals."},
    {"code": "FIN", "name": "Financial Affairs", "email": "finance@university.example",
     "description": "Tuition, fees, payments, refunds and financial clearance."},
    {"code": "ITS", "name": "IT & Technical Support", "email": "it.support@university.example",
     "description": "Student portal, LMS, university e-mail and accounts."},
    {"code": "SSV", "name": "Student Services", "email": "student.services@university.example",
     "description": "Facilities, library, campus services and general enquiries."},
]

DEPARTMENT_BY_NAME = {d["name"]: d for d in DEPARTMENTS}


def get_department(name):
    return DEPARTMENT_BY_NAME.get(name)
