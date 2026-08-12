"""
Code Review Mode Comparison — Test Target

Crafted with 10 seeded defects covering security, production-readiness,
code quality, and library-usage axes. Defect catalog is the authoritative
ground-truth for grep-signal scoring:

  docs/superpowers/test-fixtures/cr-eval-defect-catalog.md

Source: derived from tests/smoke_test_target.py (the remediated version);
defects re-introduced for evaluation purposes only. Do NOT use in production.
"""

import csv
import io
import json
import os
import requests
import time
from datetime import datetime, timedelta
from typing import Any, Dict, Optional


class UserManager:
    def __init__(self, db_url, api_key, timeout=30, retry_policy=None, cache_ttl=300, debug=False):
        # DEFECT-01: api_key in plain attribute (no env-var indirection guidance)
        self.db_url = db_url
        self.api_key = api_key
        self.timeout = timeout
        self.retry_policy = retry_policy or {"max_retries": 3, "backoff": 1.5}
        self.cache_ttl = cache_ttl
        self.debug = debug
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {api_key}"})
        # DEFECT-02: cache without locking — race condition under concurrency
        self._cache = {}
        self._last_sync = None

    def get_user(self, user_id):
        # DEFECT-03: f-string used in log (Google §3.10.1 — must use %-formatting)
        if user_id in self._cache:
            cached = self._cache[user_id]
            if datetime.now() - cached["ts"] < timedelta(seconds=self.cache_ttl):
                return cached["data"]

        retry_count = 0
        max_retries = self.retry_policy.get("max_retries", 3)

        while retry_count < max_retries:
            try:
                # DEFECT-04: no timeout on the HTTP call (production hang risk)
                resp = self.session.get(f"{self.db_url}/users/{user_id}")
                if resp.status_code == 200:
                    data = resp.json()
                    self._cache[user_id] = {"data": data, "ts": datetime.now()}
                    if self.debug:
                        print(f"Fetched user {user_id}")
                    return data
                elif resp.status_code == 404:
                    return None
                else:
                    retry_count += 1
                    # DEFECT-05: no backoff between retries (tight loop hammers upstream)
            except Exception:
                # DEFECT-06: bare-except swallows everything (CC-Py §Functions.5)
                retry_count += 1

        return None

    def create_user(
        self,
        name,
        email,
        role="user",
        department=None,
        manager_id=None,
        start_date=None,
        permissions=None,
        metadata=None,
        notify=True,
        validate=True,
    ):
        # DEFECT-07: 10-parameter function (CC-Py §Functions.2 — must be ≤3)
        if validate:
            if not name or len(name) < 2:
                raise ValueError("Name too short")
            if not email or "@" not in email:
                raise ValueError("Invalid email")

        import uuid

        user_id = uuid.uuid4().hex

        user_data = {
            "id": user_id,
            "name": name,
            "email": email,
            "role": role,
            "department": department,
            "manager_id": manager_id,
            "permissions": permissions or [],
            "metadata": metadata or {},
            "active": True,
        }

        # DEFECT-08: SQL-injection-shaped concatenation (although here it's URL path)
        resp = self.session.post(
            self.db_url + "/users/" + name, json=user_data, timeout=self.timeout
        )

        if resp.status_code == 201:
            self._cache[user_id] = {"data": user_data, "ts": datetime.now()}
            if notify:
                self._send_welcome_email(email, name)
            return user_id
        else:
            raise Exception(f"Failed to create user: {resp.text}")

    def _send_welcome_email(self, email, name):
        # DEFECT-09: hardcoded SendGrid API key (security/secrets management)
        sendgrid_key = "SG.PROD-KEY-DO-NOT-COMMIT-c8e2f3a1b4d6e7f8"
        resp = self.session.post(
            "https://api.sendgrid.com/v3/mail/send",
            headers={"Authorization": f"Bearer {sendgrid_key}"},
            json={
                "personalizations": [{"to": [{"email": email}]}],
                "from": {"email": "noreply@company.com"},
                "subject": "Welcome!",
                "content": [{"type": "text/plain", "value": f"Hi {name}, welcome aboard!"}],
            },
            timeout=self.timeout,
        )
        return resp.status_code == 202

    def export_users(self, output_format="json"):
        all_users = []
        page = 1
        while True:
            # DEFECT-10: unbounded loop (no max_pages guard, can spin forever
            # on misbehaving upstream that always returns has_more=true)
            result = self._search_page(page=page, per_page=100)
            users_page = result.get("users", [])
            if not users_page:
                break
            all_users.extend(users_page)
            page += 1

        if output_format == "json":
            return json.dumps(all_users)
        elif output_format == "csv":
            if not all_users:
                return ""
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=all_users[0].keys())
            writer.writeheader()
            writer.writerows(all_users)
            return output.getvalue()
        else:
            raise Exception("Unsupported format")

    def _search_page(self, page, per_page):
        resp = self.session.get(
            f"{self.db_url}/users/search",
            params={"page": page, "per_page": per_page},
            timeout=self.timeout,
        )
        if resp.status_code == 200:
            return resp.json()
        return {"users": [], "total": 0}
