# models.py
import requests
import json
import base64
from datetime import datetime
from config import ERPNEXT_CONFIG, ODOO_CONFIG
from logger import logger


class ERPNextClient:
    """ERPNext API Client"""
    
    def __init__(self):
        self.url = ERPNEXT_CONFIG["url"].rstrip('/')
        self.api_key = ERPNEXT_CONFIG["api_key"]
        self.api_secret = ERPNEXT_CONFIG["api_secret"]
        self.session = requests.Session()
        self.session.auth = (self.api_key, self.api_secret)
        self.session.headers.update({
            "Accept": "application/json",
            "Content-Type": "application/json"
        })
    
    def get_records(self, doctype, filters=None, fields=None, since=None, limit=100):
        """Get records from ERPNext"""
        params = {"limit_page_length": limit}
        
        if filters:
            params["filters"] = json.dumps(filters)
        if fields:
            params["fields"] = json.dumps(fields)
        if since:
            params["filters"] = json.dumps([["modified", ">", since]])
        
        url = f"{self.url}/api/resource/{doctype}"
        
        try:
            response = self.session.get(url, params=params, timeout=ERPNEXT_CONFIG["timeout"])
            response.raise_for_status()
            data = response.json()
            return data.get("data", [])
        except Exception as e:
            logger.error(f"ERPNext get_records error: {e}")
            return []
    
    def get_single_record(self, doctype, name):
        """Get single record by name"""
        url = f"{self.url}/api/resource/{doctype}/{name}"
        
        try:
            response = self.session.get(url, timeout=ERPNEXT_CONFIG["timeout"])
            response.raise_for_status()
            data = response.json()
            return data.get("data", {})
        except Exception as e:
            logger.error(f"ERPNext get_single_record error: {e}")
            return None
    
    def create_record(self, doctype, data):
        """Create a new record in ERPNext"""
        url = f"{self.url}/api/resource/{doctype}"
        
        try:
            response = self.session.post(url, json=data, timeout=ERPNEXT_CONFIG["timeout"])
            response.raise_for_status()
            return response.json().get("data", {})
        except Exception as e:
            logger.error(f"ERPNext create_record error: {e}")
            return None
    
    def update_record(self, doctype, name, data):
        """Update a record in ERPNext"""
        url = f"{self.url}/api/resource/{doctype}/{name}"
        
        try:
            response = self.session.put(url, json=data, timeout=ERPNEXT_CONFIG["timeout"])
            response.raise_for_status()
            return response.json().get("data", {})
        except Exception as e:
            logger.error(f"ERPNext update_record error: {e}")
            return None


class OdooClient:
    """Odoo API Client - Works with Odoo's JSON-RPC and REST APIs"""
    
    def __init__(self):
        self.url = ODOO_CONFIG["url"].rstrip('/')
        self.db = ODOO_CONFIG["db"]
        self.username = ODOO_CONFIG["username"]
        self.password = ODOO_CONFIG["password"]
        self.api_key = ODOO_CONFIG.get("api_key", "")
        self.uid = None
        self._authenticate()
    
    def _authenticate(self):
        """Authenticate and get user ID"""
        # Try API key first if provided
        if self.api_key:
            logger.info("Using API key for Odoo authentication")
            self.uid = 2  # Admin user ID when using API key
            return
        
        # Fall back to password authentication
        url = f"{self.url}/xmlrpc/2/common"
        
        try:
            payload = {
                "jsonrpc": "2.0",
                "method": "call",
                "params": {
                    "service": "common",
                    "method": "login",
                    "args": [self.db, self.username, self.password]
                },
                "id": 1
            }
            response = requests.post(url, json=payload, timeout=ODOO_CONFIG["timeout"])
            result = response.json()
            self.uid = result.get("result")
            
            if not self.uid:
                logger.error("Odoo authentication failed")
            else:
                logger.info(f"Odoo authenticated successfully (UID: {self.uid})")
        except Exception as e:
            logger.error(f"Odoo authentication error: {e}")
            self.uid = None
    
    def _get_headers(self):
        """Get request headers for Odoo API"""
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        return headers
    
    def execute(self, model, method, args=None, kwargs=None):
        """Execute Odoo RPC call"""
        if not self.uid and not self.api_key:
            self._authenticate()
            if not self.uid and not self.api_key:
                return None
        
        url = f"{self.url}/xmlrpc/2/object"
        
        # For API key auth, we need a different approach
        if self.api_key:
            # Use the REST API endpoint for test module
            rest_url = f"{self.url}/api/v1/test/{model.replace('.', '/')}"
            headers = self._get_headers()
            
            try:
                if method == "search_read":
                    response = requests.get(rest_url, headers=headers, timeout=ODOO_CONFIG["timeout"])
                    return response.json().get("result", [])
                elif method == "create":
                    response = requests.post(rest_url, json=args[0] if args else {}, headers=headers)
                    return response.json().get("result")
                elif method == "write":
                    response = requests.put(f"{rest_url}/{args[0][0]}", json=args[1], headers=headers)
                    return response.json().get("result")
            except Exception as e:
                logger.error(f"Odoo REST API error: {e}")
                return None
        
        # XML-RPC for password auth
        payload = {
            "jsonrpc": "2.0",
            "method": "call",
            "params": {
                "service": "object",
                "method": "execute_kw",
                "args": [
                    self.db,
                    self.uid,
                    self.password,
                    model,
                    method,
                    args or []
                ]
            },
            "id": 2
        }
        
        if kwargs:
            payload["params"]["args"].append(kwargs)
        
        try:
            response = requests.post(url, json=payload, timeout=ODOO_CONFIG["timeout"])
            result = response.json()
            
            if result.get("error"):
                logger.error(f"Odoo API error: {result['error']}")
                return None
            
            return result.get("result")
        except Exception as e:
            logger.error(f"Odoo execute error: {e}")
            return None
    
    def search_read(self, model, domain, fields=None, limit=None):
        """Search and read records"""
        return self.execute(model, "search_read", [domain], {"fields": fields, "limit": limit})
    
    def create(self, model, values):
        """Create a record"""
        return self.execute(model, "create", [values])
    
    def update(self, model, record_id, values):
        """Update a record"""
        return self.execute(model, "write", [[record_id], values])
    
    def find_by_unique_field(self, model, field, value):
        """Find record by unique field"""
        result = self.search_read(model, [[field, "=", value]], ["id"])
        if result and len(result) > 0:
            return result[0]["id"]
        return None
    
    # ================================================================
    # SPECIFIC METHODS FOR TEST MODULE
    # ================================================================
    
    def get_student_by_username(self, username):
        """Find test.student by username"""
        return self.find_by_unique_field("test.student", "username", username)
    
    def get_survey_by_title(self, title):
        """Find test.survey by title"""
        return self.find_by_unique_field("test.survey", "title", title)
    
    def create_student(self, name, username, student_class=None, partner_id=None):
        """Create a test.student record"""
        vals = {
            "name": name,
            "username": username,
        }
        if student_class:
            vals["student_class"] = student_class
        if partner_id:
            vals["partner_id"] = partner_id
        
        return self.create("test.student", vals)
    
    def create_survey(self, title, description=None, active=True):
        """Create a test.survey record"""
        vals = {
            "title": title,
            "description": description or "",
            "active": active,
            "scoring_type": "scoring_with_answers",
            "questions_layout": "page_per_question",
            "questions_selection": "random",
            "access_mode": "public",
        }
        return self.create("test.survey", vals)
    
    def create_question(self, survey_id, question_text, question_type="simple_choice"):
        """Create a test.question record"""
        vals = {
            "survey_id": survey_id,
            "question": question_text,
            "question_type": question_type,
            "is_scored": True,
            "constr_mandatory": True,
        }
        return self.create("test.question", vals)
    
    def create_answer(self, question_id, value, is_correct=False, answer_score=1.0):
        """Create a test.question.answer record"""
        vals = {
            "question_id": question_id,
            "value": value,
            "is_correct": is_correct,
            "answer_score": answer_score,
        }
        return self.create("test.question.answer", vals)
    
    def create_user_input(self, survey_id, student_id, scoring_percentage, scoring_success, 
                          start_datetime=None, end_datetime=None):
        """Create a test.user_input record (exam attempt)"""
        vals = {
            "survey_id": survey_id,
            "student_id": student_id,
            "scoring_percentage": scoring_percentage,
            "scoring_success": scoring_success,
            "state": "done",
        }
        if start_datetime:
            vals["start_datetime"] = start_datetime
        if end_datetime:
            vals["end_datetime"] = end_datetime
        
        # Also set student info fields
        student = self.execute("test.student", "read", [[student_id]], {"fields": ["name", "username"]})
        if student:
            vals["student_fullname"] = student[0].get("name")
            vals["student_username"] = student[0].get("username")
        
        return self.create("test.user_input", vals)