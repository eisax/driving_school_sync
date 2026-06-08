import xmlrpc.client
import logging
from config import ODOO_CONFIG

logger = logging.getLogger(__name__)


class OdooClient:
    """Odoo XML-RPC Client for Test Module"""

    def __init__(self):
        self.url = ODOO_CONFIG["url"].rstrip("/")
        self.db = ODOO_CONFIG["db"]
        self.username = ODOO_CONFIG["username"]
        self.password = ODOO_CONFIG["password"]

        self.uid = None
        self.common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common")
        self.object = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object")

        # cache of model -> field names
        self._field_cache = {}

        self._authenticate()

    # ================================================================
    # AUTH
    # ================================================================

    def _authenticate(self):
        """Authenticate with Odoo and get UID"""
        try:
            self.uid = self.common.authenticate(
                self.db,
                self.username,
                self.password,
                {}
            )

            if self.uid:
                logger.info(f"Odoo authenticated (UID: {self.uid})")
            else:
                logger.error("Odoo authentication failed (check db/user/password/url)")

        except Exception as e:
            logger.error(f"Odoo authentication error: {e}")
            self.uid = None

    # ================================================================
    # CORE EXECUTE
    # ================================================================

    def _execute(self, model, method, args=None, kwargs=None):
        """Execute Odoo RPC call"""
        if not self.uid:
            self._authenticate()
            if not self.uid:
                return None

        try:
            return self.object.execute_kw(
                self.db,
                self.uid,
                self.password,
                model,
                method,
                args or [],
                kwargs or {}
            )

        except Exception as e:
            logger.error(f"Odoo execute error: {e}")
            raise

    # ================================================================
    # GENERIC METHODS
    # ================================================================

    def search(self, model, domain, limit=None):
        args = [domain]
        kwargs = {}
        if limit:
            kwargs["limit"] = limit
        return self._execute(model, "search", args, kwargs)

    def get_model_fields(self, model):
        """Return list of field names for a model (cached)."""
        if model in self._field_cache:
            return self._field_cache[model]

        try:
            res = self._execute(model, "fields_get", [], {"attributes": ["string"]})
            if isinstance(res, dict):
                fields = list(res.keys())
                self._field_cache[model] = fields
                return fields
        except Exception as e:
            logger.warning(f"Unable to fetch fields for {model}: {e}")

        self._field_cache[model] = []
        return []

    def has_field(self, model, field_name):
        return field_name in self.get_model_fields(model)

    def search_read(self, model, domain, fields=None, limit=None):
        args = [domain]
        kwargs = {}

        if fields:
            kwargs["fields"] = fields
        if limit:
            kwargs["limit"] = limit

        return self._execute(model, "search_read", args, kwargs) or []

    def read(self, model, ids, fields=None):
        args = [ids]

        if fields:
            args.append({"fields": fields})

        return self._execute(model, "read", args) or []

    def create(self, model, values):
        max_tries = 5
        vals = dict(values or {})
        import re

        for _ in range(max_tries):
            try:
                return self._execute(model, "create", [vals])
            except Exception as e:
                msg = str(e)
                m = re.search(r"Invalid field '\\'?([a-zA-Z0-9_]+)\\'? in", msg)
                if m:
                    bad = m.group(1)
                    if bad in vals:
                        logger.warning(f"Removing unknown field '{bad}' for model {model} and retrying create")
                        vals.pop(bad, None)
                        continue
                raise

    def update(self, model, record_id, values):
        max_tries = 5
        vals = dict(values or {})
        import re

        for _ in range(max_tries):
            try:
                return self._execute(model, "write", [[record_id], vals])
            except Exception as e:
                msg = str(e)
                m = re.search(r"Invalid field '\\'?([a-zA-Z0-9_]+)\\'? in", msg)
                if m:
                    bad = m.group(1)
                    if bad in vals:
                        logger.warning(f"Removing unknown field '{bad}' for model {model} and retrying update")
                        vals.pop(bad, None)
                        continue
                raise

    def _normalize_ids(self, record_id):
        if isinstance(record_id, (list, tuple)):
            normalized = []
            for item in record_id:
                if isinstance(item, (list, tuple)):
                    normalized.extend(item)
                else:
                    normalized.append(item)
            return normalized
        return record_id

    def delete(self, model, record_id):
        if record_id is None:
            return None

        if isinstance(record_id, (list, tuple)):
            ids = self._normalize_ids(record_id)
            return self._execute(model, "unlink", [ids])
        return self._execute(model, "unlink", [[record_id]])

    # ================================================================
    # DOMAIN HELPERS (TEST MODULE)
    # ================================================================

    def get_student_by_username(self, username):
        result = self.search_read(
            "test.student",
            [["username", "=", username]]
        )
        return result[0] if result else None

    def get_student_by_id_number(self, id_number):
        # Prefer searching test.student directly if the field exists there
        if self.has_field("test.student", "student_id_number"):
            res = self.search_read("test.student", [["student_id_number", "=", id_number]])
            return res[0] if res else None

        # Fallback: search test.user_input for a mapping
        user_inputs = self.search_read(
            "test.user_input",
            [["student_id_number", "=", id_number]],
            fields=["student_id"]
        )

        if user_inputs and user_inputs[0].get("student_id"):
            res = self.read("test.student", [user_inputs[0]["student_id"]])
            return res[0] if res else None

        return None

    def get_survey_by_title(self, title):
        result = self.search_read(
            "test.survey",
            [["title", "=", title]]
        )
        return result[0] if result else None

    def get_question_by_text(self, question_text, survey_id=None):
        domain = [["question", "=", question_text]]

        if survey_id:
            domain.append(["survey_id", "=", survey_id])

        result = self.search_read("test.question", domain)
        return result[0] if result else None

    # ================================================================
    # CREATE METHODS
    # ================================================================

    def create_student(self, name, username, student_class, id_number=None, partner_id=None):
        vals = {
            "name": name,
            "username": username,
            "student_class": student_class,
        }

        # set id_number into the appropriate field if present on model
        if id_number:
            # prefer custom student_id_number, fallback to id_number
            if self.has_field("test.student", "student_id_number"):
                vals["student_id_number"] = id_number
            elif self.has_field("test.student", "id_number"):
                vals["id_number"] = id_number
        if partner_id:
            vals["partner_id"] = partner_id

        return self.create("test.student", vals)

    def create_survey(self, title, description=None, active=True):
        vals = {
            "title": title,
            "active": active,
        }

        if description:
            vals["description"] = description

        return self.create("test.survey", vals)

    def create_question(self, survey_id, question_text, question_type="simple_choice",
                        question_image=None, sequence=10):

        vals = {
            "survey_id": survey_id,
            "question": question_text,
            "question_type": question_type,
            "sequence": sequence,
        }

        if question_image:
            if self.has_field("test.question", "question_image"):
                vals["question_image"] = question_image
            else:
                logger.warning("Odoo model test.question has no field 'question_image'; skipping image")

        return self.create("test.question", vals)

    def create_answer(self, question_id, value=None, is_correct=False, answer_score=1.0, answer_image=None, filename=None):
        vals = {
            "question_id": question_id,
        }

        if value is not None:
            vals["value"] = value

        vals["is_correct"] = is_correct
        vals["answer_score"] = answer_score

        # support answer image if available on model
        if answer_image and self.has_field("test.question.answer", "answer_image"):
            vals["answer_image"] = answer_image
            if filename and self.has_field("test.question.answer", "answer_image_filename"):
                vals["answer_image_filename"] = filename

        return self.create("test.question.answer", vals)

    def create_user_input(self, survey_id, student_id, student_fullname,
                           student_username, student_class, student_id_number=None):

        vals = {
            "survey_id": survey_id,
            "student_id": student_id,
            "student_fullname": student_fullname,
            "student_username": student_username,
            "student_class": student_class,
            "state": "new",
        }

        if student_id_number:
            if self.has_field("test.user_input", "student_id_number"):
                vals["student_id_number"] = student_id_number
            elif self.has_field("test.user_input", "id_number"):
                vals["id_number"] = student_id_number

        return self.create("test.user_input", vals)

    def get_settings(self):
        result = self.search_read("test.settings", [], limit=1)
        return result[0] if result else None