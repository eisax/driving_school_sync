# sync_engine.py

from datetime import datetime, date
import logging

from config import FIELD_MAPPINGS
from erpnext_client import ERPNextClient
from odoo_client import OdooClient
from duplicate_handler import DuplicateHandler

logger = logging.getLogger(__name__)


class SyncEngine:

    def __init__(self):
        self.erpnext = ERPNextClient()
        self.odoo = OdooClient()
        self.duplicate_handler = DuplicateHandler()

    # ================================================================
    # SAFE CLEANER
    # ================================================================
    def _clean(self, value):
        if isinstance(value, (datetime, date)):
            return value.isoformat()

        if isinstance(value, dict):
            return {k: self._clean(v) for k, v in value.items()}

        if isinstance(value, list):
            return [self._clean(v) for v in value]

        return value

    # ================================================================
    # SAFE ODOO VALUE (NO None)
    # ================================================================
    def _safe(self, value, default=""):
        return default if value is None else value

    # ================================================================
    # STUDENTS
    # ================================================================
    def sync_students(self):
        logger.info("Syncing students...")

        students = self.erpnext.get_students(since=None) or []
        students = self._clean(students)

        class_map = FIELD_MAPPINGS["student"]["class_mapping"]

        success = 0

        for s in students:
            try:
                erp_id = s.get("name")  # IMPORTANT: ERPNext ID

                full_name = f"{s.get('first_name','')} {s.get('last_name','')}".strip()

                username = s.get("id_number") or erp_id

                # Prefer finding by id_number mapping if available
                mapped_id_field = FIELD_MAPPINGS["student"]["fields"].get("id_number")
                existing = None
                if s.get("id_number") and mapped_id_field:
                    existing = self.odoo.get_student_by_id_number(s.get("id_number"))
                if not existing:
                    existing = self.odoo.get_student_by_username(username)

                payload = {"name": full_name}

                # add username if present (some Odoo installs may accept it)
                payload["username"] = username

                # student class mapped
                mapped_class_field = FIELD_MAPPINGS["student"].get("class_mapping")
                payload_field_for_class = FIELD_MAPPINGS["student"]["fields"].get("license_class", "student_class")
                payload[payload_field_for_class] = class_map.get(s.get("license_class"), "class4")

                # id number mapped field (ERPNext -> Odoo) - only include if field exists
                if mapped_id_field and self.odoo.has_field("test.student", mapped_id_field):
                    payload[mapped_id_field] = self._safe(s.get("id_number"))
                else:
                    if mapped_id_field:
                        logger.warning(f"Mapped student id field '{mapped_id_field}' does not exist on test.student; skipping")

                if existing:
                    self.odoo.update("test.student", existing["id"], payload)
                    target_id = existing["id"]
                else:
                    target_id = self.odoo.create_student(**payload)

                self.duplicate_handler.mark_synced(
                    "erpnext", "Driving School Student",
                    erp_id, s,
                    "odoo", "test.student", target_id
                )

                success += 1

            except Exception as e:
                logger.error(f"Student sync failed: {e}")

        return {"total": len(students), "success": success}

    # ================================================================
    # EXAMS
    # ================================================================
    def sync_exams(self):
        logger.info("Syncing exams...")

        exams = self.erpnext.get_exams(since=None) or []
        exams = self._clean(exams)

        success = 0

        for e in exams:
            try:
                erp_id = e.get("name")

                title = e.get("exam_name") or erp_id

                existing = self.odoo.get_survey_by_title(title)

                payload = {
                    "title": title,
                    "description": self._safe(e.get("description")),
                    "active": bool(e.get("is_active", 1)),
                }

                if existing:
                    self.odoo.update("test.survey", existing["id"], payload)
                    target_id = existing["id"]
                else:
                    target_id = self.odoo.create_survey(**payload)

                self.duplicate_handler.mark_synced(
                    "erpnext", "Driving School Exam",
                    erp_id, e,
                    "odoo", "test.survey", target_id
                )

                success += 1

            except Exception as e:
                logger.error(f"Exam sync failed: {e}")

        return {"total": len(exams), "success": success}

    # ================================================================
    # QUESTIONS
    # ================================================================
    def sync_questions(self):
        logger.info("Syncing questions...")

        questions = self.erpnext.get_questions(since=None) or []
        questions = self._clean(questions)

        success = 0

        for q in questions:
            try:
                # accept multiple possible text fields
                text = q.get("question_text") or q.get("question") or q.get("title") or q.get("question_title")

                # exam may be a dict, a string, or a link (name). Resolve to a display title.
                exam_field = q.get("exam")
                exam_name = None
                if isinstance(exam_field, dict):
                    exam_name = exam_field.get("exam_name") or exam_field.get("name")
                elif isinstance(exam_field, str):
                    # sometimes ERPNext returns the linked doc name rather than the display value
                    # try to load the Driving School Exam doc to read the human title
                    exam_doc = self.erpnext.get_by_name("Driving School Exam", exam_field)
                    if exam_doc:
                        exam_name = exam_doc.get("exam_name") or exam_doc.get("title") or exam_doc.get("name")
                    else:
                        exam_name = exam_field

                if not text or not exam_name:
                    logger.info(f"Skipping question missing text or exam: {q.get('name')}")
                    logger.info(f"Question keys sample: {list(q.keys())} | sample vals: {{'question_text': q.get('question_text'), 'question': q.get('question'), 'exam': q.get('exam'), 'option_1': q.get('option_1'), 'option_1_image': q.get('option_1_image')}}")
                    continue

                survey = self.odoo.get_survey_by_title(exam_name)
                if not survey:
                    logger.info(f"Skipping question, survey not found for exam '{exam_name}'")
                    continue

                # question image (ERPNext attach image -> base64 + filename)
                question_image_b64 = None
                question_image_filename = None
                if q.get("question_image"):
                    info = self.erpnext.get_file_info(q.get("question_image"))
                    if info:
                        question_image_b64 = info.get("b64")
                        question_image_filename = info.get("filename")

                options = []
                # detect image options either via explicit flag or presence of image fields
                opts_are_images = bool(q.get("options_are_images")) or any(q.get(f"option_{i}_image") for i in (1, 2, 3))

                if opts_are_images:
                    # use option_?_image fields and fall back to label fields
                    for label, img_field, label_field in [("A", "option_1_image", "option_1_label"),
                                                          ("B", "option_2_image", "option_2_label"),
                                                          ("C", "option_3_image", "option_3_label")]:
                        img = q.get(img_field)
                        if img:
                            info = self.erpnext.get_file_info(img)
                            b64 = info.get("b64") if info else None
                            fname = info.get("filename") if info else None
                            options.append({
                                "value": q.get(label_field) or q.get(img_field) or "",
                                "is_correct": q.get("correct_answer") == label,
                                "answer_score": 1 if q.get("correct_answer") == label else 0,
                                "sequence": len(options) + 1,
                                "answer_image": b64,
                                "filename": fname,
                            })
                else:
                    # accept multiple field name variants for text options
                    for label, field_variants in [("A", ["option_1", "option_1_label", "option_1_text"]),
                                                   ("B", ["option_2", "option_2_label", "option_2_text"]),
                                                   ("C", ["option_3", "option_3_label", "option_3_text"])]:
                        val = None
                        for f in field_variants:
                            if q.get(f):
                                val = q.get(f)
                                break
                        if val:
                            options.append({
                                "value": val,
                                "is_correct": q.get("correct_answer") == label,
                                "answer_score": 1 if q.get("correct_answer") == label else 0,
                                "sequence": len(options) + 1
                            })

                if len(options) < 2:
                    logger.info(f"Skipping question '{(text or '')[:40]}' - insufficient options")
                    continue

                existing = self.odoo.get_question_by_text(text, survey["id"])

                if existing:
                    self.odoo.update("test.question", existing["id"], {"question": text})
                    answer_ids = self.odoo.search("test.question.answer", [["question_id", "=", existing["id"]]])
                    if answer_ids:
                        self.odoo.delete("test.question.answer", answer_ids)
                    qid = existing["id"]
                else:
                    qid = self.odoo.create_question(
                        survey_id=survey["id"],
                        question_text=text,
                        question_type="simple_choice",
                        question_image=question_image_b64
                    )

                for opt in options:
                    try:
                        ai = opt.pop("answer_image", None)
                        filename = opt.pop("filename", None)
                        if ai and self.odoo.has_field("test.question.answer", "answer_image"):
                            self.odoo.create_answer(qid, answer_image=ai, filename=filename,
                                                     value=opt.get("value"), is_correct=opt.get("is_correct"), answer_score=opt.get("answer_score"))
                        else:
                            self.odoo.create_answer(qid, value=opt.get("value"), is_correct=opt.get("is_correct"), answer_score=opt.get("answer_score"))
                    except Exception as e:
                        logger.error(f"Failed to create answer for question {qid}: {e}")

                success += 1

            except Exception as e:
                logger.error(f"Question sync error: {e}")

        return {"total": len(questions), "success": success}

    # ================================================================
    # ATTEMPTS (FIXED - NO None SENT TO ODOO)
    # ================================================================
    def sync_exam_attempts(self):
        logger.info("Syncing exam attempts...")

        attempts = self.erpnext.get_exam_attempts(since=None) or []
        attempts = self._clean(attempts)

        success = 0

        for a in attempts:
            try:
                student_id = self.map_student(a.get("student"))
                exam_id = self.map_exam(a.get("exam"))

                if not student_id or not exam_id:
                    logger.warning(f"Skipping {a.get('name')} missing mapping")
                    continue

                payload = {
                    "survey_id": exam_id,
                    "student_id": student_id,
                    "start_time": self._safe(a.get("start_time")),
                    "end_time": self._safe(a.get("end_time")),
                    "status": self._safe(a.get("status"), "draft"),
                    "total_questions": a.get("total_questions", 0) or 0,
                    "correct_answers": a.get("correct_answers", 0) or 0,
                    "score_percentage": a.get("score_percentage", 0) or 0,
                    "passed": bool(a.get("passed", False)),
                }

                existing = self.duplicate_handler.find_target_id(
                    "erpnext", "Exam Attempt", a.get("name")
                )

                if existing:
                    self.odoo.update("test.user_input", existing, payload)
                    tid = existing
                else:
                    tid = self.odoo.create("test.user_input", payload)

                self.duplicate_handler.mark_synced(
                    "erpnext", "Exam Attempt",
                    a.get("name"), a,
                    "odoo", "test.user_input", tid
                )

                success += 1

            except Exception as e:
                logger.error(f"Attempt sync failed {a.get('name')}: {e}")

        return {"total": len(attempts), "success": success}

    # ================================================================
    # MAPPING (FIXED)
    # ================================================================
    def map_student(self, student_name):
        if not student_name:
            return None

        s = self.erpnext.get_by_name("Driving School Student", student_name)
        if not s:
            return None

        username = s.get("id_number") or s.get("name")

        # Try finding by mapped id number first
        mapped_id_field = FIELD_MAPPINGS["student"]["fields"].get("id_number")
        odoo = None
        if s.get("id_number") and mapped_id_field:
            odoo = self.odoo.get_student_by_id_number(s.get("id_number"))

        if not odoo:
            odoo = self.odoo.get_student_by_username(username)

        if odoo:
            return odoo["id"]

        return self.odoo.create_student(
            name=f"{s.get('first_name','')} {s.get('last_name','')}",
            username=username,
            student_class=s.get("license_class", "class4"),
            id_number=s.get("id_number")
        )

    def map_exam(self, exam_name):
        if not exam_name:
            return None

        survey = self.odoo.get_survey_by_title(exam_name)
        if survey:
            return survey["id"]

        return None

    # Compatibility wrappers expected by sync_service
    def sync_all_students(self):
        result = self.sync_students()
        return {"total": result.get("total", 0), "success_count": result.get("success", 0)}

    def sync_all_exams(self):
        result = self.sync_exams()
        return {"total": result.get("total", 0), "success_count": result.get("success", 0)}

    def sync_all_questions(self):
        result = self.sync_questions()
        return {"total": result.get("total", 0), "success_count": result.get("success", 0)}

    def sync_all_attempts(self):
        result = self.sync_exam_attempts()
        return {"total": result.get("total", 0), "success_count": result.get("success", 0)}