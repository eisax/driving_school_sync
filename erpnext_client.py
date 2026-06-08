import requests
import json
import base64
from datetime import datetime, date
from config import ERPNEXT_CONFIG
import logging
import os
import time
from urllib.parse import urlparse, unquote

logger = logging.getLogger(__name__)


class ERPNextClient:
    """ERPNext API Client for Driving School module"""

    def __init__(self):
        self.url = ERPNEXT_CONFIG["url"].rstrip('/')
        self.api_key = ERPNEXT_CONFIG["api_key"]
        self.api_secret = ERPNEXT_CONFIG["api_secret"]

        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"token {self.api_key}:{self.api_secret}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })

    # ================================================================
    # SAFE SERIALIZER (CRITICAL FIX)
    # ================================================================
    def _safe(self, value):
        """Convert anything into JSON-safe format"""
        if isinstance(value, (datetime, date)):
            return value.isoformat()

        if isinstance(value, dict):
            return {k: self._safe(v) for k, v in value.items()}

        if isinstance(value, (list, tuple)):
            return [self._safe(v) for v in value]

        return value

    # ================================================================
    def _request(self, method, endpoint, data=None, params=None):
        url = f"{self.url}/api/resource/{endpoint}"

        try:
            if params:
                params = self._safe(params)

            if method == "GET":
                response = self.session.get(url, params=params, timeout=ERPNEXT_CONFIG["timeout"])

            elif method == "POST":
                response = self.session.post(url, json=self._safe(data), timeout=ERPNEXT_CONFIG["timeout"])

            elif method == "PUT":
                response = self.session.put(url, json=self._safe(data), timeout=ERPNEXT_CONFIG["timeout"])

            elif method == "DELETE":
                response = self.session.delete(url, timeout=ERPNEXT_CONFIG["timeout"])

            else:
                return None

            response.raise_for_status()
            result = response.json()
            return result.get("data", result)

        except requests.exceptions.RequestException as e:
            logger.error(f"ERPNext API error: {e}")
            return None

    # ================================================================
    def get_all(self, doctype, filters=None, fields=None, limit=None, page_size=200):
        params = {}

        if filters:
            params["filters"] = json.dumps(self._safe(filters))

        if fields:
            params["fields"] = json.dumps(fields)

        # ERPNext REST defaults to a small page size if unspecified.
        params["limit_page_length"] = min(limit, page_size) if limit else page_size
        params["limit_start"] = 0

        results = []

        while True:
            page = self._request("GET", doctype, params=params) or []
            if not page:
                break

            results.extend(page)

            if limit and len(results) >= limit:
                return results[:limit]

            if len(page) < params["limit_page_length"]:
                break

            params["limit_start"] += params["limit_page_length"]

        return results

    def get_by_name(self, doctype, name):
        return self._request("GET", f"{doctype}/{name}")

    # ================================================================
    # FILE HANDLING
    # ================================================================
    def _build_file_url(self, file_ref):
        if not file_ref:
            return None

        if isinstance(file_ref, dict):
            file_ref = file_ref.get("file_url") or file_ref.get("url") or file_ref.get("name")

        if not isinstance(file_ref, str):
            return None

        if file_ref.startswith("http"):
            return file_ref

        if file_ref.startswith("/"):
            return f"{self.url}{file_ref}"

        return f"{self.url}/{file_ref.lstrip('/') }"

    def _build_file_url_candidates(self, file_ref):
        url = self._build_file_url(file_ref)
        if not url:
            return []

        candidates = [url]
        if url.startswith(self.url):
            path = url[len(self.url):]
            if path.startswith("/private/files/"):
                candidates.append(f"{self.url}/files/{path[len('/private/files/'):]}")
            elif path.startswith("/files/"):
                candidates.append(f"{self.url}/private/files/{path[len('/files/'):]}")

        return candidates

    def get_file_base64(self, file_ref):
        info = self.get_file_info(file_ref)
        return info.get("b64") if info else None

    def get_file_info(self, file_ref, max_retries=3, backoff_factor=0.5):
        """Return {'b64': <base64str>, 'filename': <name>} or None.

        This tries sensible URL variants and applies a small retry/backoff
        to tolerate transient 500s from ERPNext static file endpoints.
        """
        urls = self._build_file_url_candidates(file_ref)
        if not urls:
            return None

        last_error = None
        for url in urls:
            # derive filename from url if possible
            parsed = urlparse(url)
            filename = unquote(os.path.basename(parsed.path)) or None

            for attempt in range(1, max_retries + 1):
                try:
                    res = self.session.get(url, timeout=ERPNEXT_CONFIG["timeout"])
                    res.raise_for_status()
                    return {
                        "b64": base64.b64encode(res.content).decode("utf-8"),
                        "filename": filename,
                    }
                except requests.exceptions.RequestException as e:
                    last_error = e
                    logger.info(f"ERPNext file download attempt {attempt}/{max_retries} failed for {url}: {e}")
                    # exponential backoff
                    time.sleep(backoff_factor * (2 ** (attempt - 1)))
                    continue

        logger.error(f"File download failed for {file_ref}: {last_error}")
        return None

    # ================================================================
    # CRUD
    # ================================================================
    def create(self, doctype, data):
        return self._request("POST", doctype, data=data)

    def update(self, doctype, name, data):
        return self._request("PUT", f"{doctype}/{name}", data=data)

    # ================================================================
    # DRIVING SCHOOL METHODS
    # ================================================================
    def get_students(self, since=None):
        filters = []
        if since:
            filters.append(["modified", ">", since.isoformat() if hasattr(since, "isoformat") else since])
        return self.get_all("Driving School Student", filters=filters or None)

    def get_exams(self, since=None):
        filters = []
        if since:
            filters.append(["modified", ">", since.isoformat() if hasattr(since, "isoformat") else since])
        return self.get_all("Driving School Exam", filters=filters or None)

    def get_questions(self, since=None):
        filters = []
        if since:
            filters.append(["modified", ">", since.isoformat() if hasattr(since, "isoformat") else since])
        # request all fields so we can access attachments and option fields
        return self.get_all("Driving School Question", filters=filters or None, fields=["*"])

    def get_exam_attempts(self, since=None):
        filters = []
        if since:
            filters.append(["modified", ">", since.isoformat() if hasattr(since, "isoformat") else since])
        return self.get_all("Exam Attempt", filters=filters or None)