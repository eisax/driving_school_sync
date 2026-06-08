# config.py
import os
from dotenv import load_dotenv

load_dotenv()

# ERPNext Configuration
ERPNEXT_CONFIG = {
    "url": os.environ.get("ERPNEXT_URL", ""),
    "api_key": os.environ.get("ERPNEXT_API_KEY", ""),
    "api_secret": os.environ.get("ERPNEXT_API_SECRET", ""),
    "timeout": 30,
}

# Odoo Configuration
ODOO_CONFIG = {
    "url": os.environ.get("ODOO_URL", ""),
    "db": os.environ.get("ODOO_DB", ""),
    "username": os.environ.get("ODOO_USERNAME", ""),
    "password": os.environ.get("ODOO_PASSWORD", ""),
    "timeout": 30,
}

# Sync Configuration
SYNC_CONFIG = {
    "interval_seconds": int(os.environ.get("SYNC_INTERVAL_SECONDS", 60)),
    "sync_interval_seconds": int(os.environ.get("SYNC_INTERVAL_SECONDS", 60)),
    "batch_size": 50,
    "log_level": os.environ.get("LOG_LEVEL", "INFO"),
    "entities": ["student", "exam", "question"],
}

# Field Mappings: ERPNext -> Odoo
FIELD_MAPPINGS = {
    "student": {
        "erpnext_doctype": "Driving School Student",
        "odoo_model": "test.student",
        "unique_fields": ["id_number", "username"],
        "fields": {
            "first_name": "name",  # Will combine first+last
            "last_name": None,      # Special handling
            "id_number": None,
            "license_class": "student_class",
            "email": "email",
            "mobile": "phone",
        },
        "class_mapping": {
            "Class 1": "class1",
            "Class 2": "class2", 
            "Class 4": "class4",
            "Class 2 & 4": "class2and4",
        }
    },
    "exam": {
        "erpnext_doctype": "Driving School Exam",
        "odoo_model": "test.survey",
        "unique_fields": ["exam_name"],
        "fields": {
            "exam_name": "title",
            "description": "description",
            "is_active": "active",
            "license_class": None,  # Stored separately
        }
    },
    "question": {
        "erpnext_doctype": "Driving School Question",
        "odoo_model": "test.question",
        "unique_fields": ["question_text"],
        "fields": {
            "question_text": "question",
            "question_image": "question_image",
            "exam": "survey_id",  # Need to map exam name to survey id
            "options_are_images": None,
            "option_1": None,     # Handled via answers
            "option_2": None,
            "option_3": None,
            "correct_answer": None,
        }
    },
    "exam_attempt": {
        "erpnext_doctype": "Exam Attempt",
        "odoo_model": "test.user_input",
        "unique_fields": ["name"],
        "fields": {
            "student": "student_id",      # Map ERPNext student to Odoo student
            "exam": "survey_id",          # Map ERPNext exam to Odoo survey
            "score_percentage": "scoring_percentage",
            "passed": "scoring_success",
            "start_time": "start_datetime",
            "end_time": "end_datetime",
            "correct_answers": "scoring_answers",
        }
    }
}