"""
Smoke test target for the Code Review Board.
Remediated per board synthesis report — security, production-readiness,
code quality, and library usage fixes applied.
"""

import csv
import hashlib
import io
import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

import requests

logger = logging.getLogger(__name__)

MAX_RETRIES = 3


class UserManager:

    def __init__(self, db_url: str, api_key: str, timeout: int = 30,
                 retry_policy: dict | None = None,
                 cache_ttl: int = 300, debug: bool = False):
        self.db_url = db_url
        self.api_key = api_key
        self.timeout = timeout
        self.retry_policy = retry_policy or {"max_retries": 3, "backoff": 1.5}
        self.cache_ttl = cache_ttl
        self.debug = debug
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {api_key}"})
        self._cache: dict[str, dict] = {}
        self._cache_lock = threading.Lock()
        self._last_sync = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.session.close()

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self._cache_lock:
            if user_id in self._cache:
                cached = self._cache[user_id]
                if datetime.now() - cached["ts"] < timedelta(seconds=self.cache_ttl):
                    return cached["data"]

        retry_count = 0
        max_retries = self.retry_policy.get("max_retries", MAX_RETRIES)
        backoff = self.retry_policy.get("backoff", 1.5)

        while retry_count < max_retries:
            try:
                resp = self.session.get(
                    f"{self.db_url}/users/{user_id}",
                    timeout=self.timeout
                )
                if resp.status_code == 200:
                    data = resp.json()
                    with self._cache_lock:
                        self._cache[user_id] = {"data": data, "ts": datetime.now()}
                    if self.debug:
                        logger.debug("Fetched user %s", user_id)
                    return data
                elif resp.status_code == 404:
                    return None
                elif resp.status_code == 429:
                    retry_count += 1
                    time.sleep(backoff * retry_count)
                else:
                    retry_count += 1
            except requests.exceptions.Timeout:
                retry_count += 1
            except requests.exceptions.ConnectionError:
                retry_count += 1
            except Exception as e:
                logger.error("Unexpected error fetching user %s: %s", user_id, e)
                return None

        return None

    def create_user(self, name, email, role="user", department=None,
                    manager_id=None, start_date=None, permissions=None,
                    metadata=None, notify=True, validate=True) -> str:
        if validate:
            if not name or len(name) < 2:
                raise ValueError("Name too short")
            if not email or "@" not in email:
                raise ValueError("Invalid email")
            if role not in ["user", "admin", "manager", "viewer", "editor"]:
                raise ValueError(f"Invalid role: {role}")
            if department and len(department) > 100:
                raise ValueError("Department name too long")
            if manager_id:
                mgr = self.get_user(manager_id)
                if not mgr:
                    raise ValueError(f"Manager {manager_id} not found")
                if mgr.get("role") not in ["admin", "manager"]:
                    raise ValueError("Manager must have admin or manager role")

        user_id = uuid.uuid4().hex

        user_data = {
            "id": user_id,
            "name": name,
            "email": email,
            "role": role,
            "department": department,
            "manager_id": manager_id,
            "start_date": start_date or datetime.now().isoformat(),
            "permissions": permissions or [],
            "metadata": metadata or {},
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "active": True
        }

        resp = self.session.post(
            f"{self.db_url}/users",
            json=user_data,
            timeout=self.timeout
        )

        if resp.status_code == 201:
            with self._cache_lock:
                self._cache[user_id] = {"data": user_data, "ts": datetime.now()}
            if notify:
                self._send_welcome_email(email, name)
            return user_id
        else:
            raise Exception(f"Failed to create user: {resp.text}")

    def _send_welcome_email(self, email: str, name: str) -> bool:
        sendgrid_key = os.environ.get("SENDGRID_API_KEY")
        if not sendgrid_key:
            logger.warning("SENDGRID_API_KEY not set; skipping welcome email for %s", email)
            return False

        try:
            resp = self.session.post(
                "https://api.sendgrid.com/v3/mail/send",
                headers={"Authorization": f"Bearer {sendgrid_key}"},
                json={
                    "personalizations": [{"to": [{"email": email}]}],
                    "from": {"email": "noreply@company.com"},
                    "subject": "Welcome!",
                    "content": [{"type": "text/plain",
                                 "value": f"Hi {name}, welcome aboard!"}]
                },
                timeout=self.timeout
            )
            return resp.status_code == 202
        except Exception as e:
            logger.error("Failed to send welcome email to %s: %s", email, e)
            return False

    def bulk_update_roles(self, user_ids: list, new_role: str) -> dict:
        results = {"success": [], "failed": []}
        for uid in user_ids:
            user = self.get_user(uid)
            if user:
                user["role"] = new_role
                user["updated_at"] = datetime.now().isoformat()
                resp = self.session.put(
                    f"{self.db_url}/users/{uid}",
                    json=user,
                    timeout=self.timeout
                )
                if resp.status_code == 200:
                    with self._cache_lock:
                        self._cache[uid] = {"data": user, "ts": datetime.now()}
                    results["success"].append(uid)
                else:
                    results["failed"].append(uid)
            else:
                results["failed"].append(uid)
        return results

    def search_users(self, query: str = None, role: str = None,
                     department: str = None, active: bool = None,
                     page: int = 1, per_page: int = 50) -> Dict:
        params = {}
        if query:
            params["q"] = query
        if role:
            params["role"] = role
        if department:
            params["department"] = department
        if active is not None:
            params["active"] = str(active).lower()
        params["page"] = page
        params["per_page"] = per_page

        resp = self.session.get(
            f"{self.db_url}/users/search",
            params=params,
            timeout=self.timeout
        )

        if resp.status_code == 200:
            return resp.json()
        return {"users": [], "total": 0}

    def export_users(self, output_format: str = "json") -> str:
        all_users = []
        page = 1
        max_pages = 1000
        while page <= max_pages:
            result = self.search_users(page=page, per_page=100)
            users_page = result.get("users", [])
            if not users_page:
                break
            all_users.extend(users_page)
            if len(all_users) >= result.get("total", 0):
                break
            page += 1

        if output_format == "json":
            return json.dumps(all_users, indent=2)
        elif output_format == "csv":
            if not all_users:
                return ""
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=all_users[0].keys())
            writer.writeheader()
            writer.writerows(all_users)
            return output.getvalue()
        else:
            raise ValueError(f"Unsupported format: {output_format}")

    def sync_with_ldap(self, ldap_url: str, ldap_bind_dn: str,
                       ldap_password: str) -> int:
        import ldap3
        import ssl

        tls = ldap3.Tls(validate=ssl.CERT_REQUIRED)
        server = ldap3.Server(ldap_url, use_ssl=True, tls=tls)
        conn = ldap3.Connection(server, ldap_bind_dn, ldap_password)

        if not conn.bind():
            raise ConnectionError(f"LDAP bind failed: {conn.result}")

        try:
            conn.search("dc=company,dc=com", "(objectClass=person)",
                         attributes=["cn", "mail", "department"])

            synced = 0
            for entry in conn.entries:
                name = str(entry.cn)
                email = str(entry.mail)
                dept = str(entry.department) if hasattr(entry, "department") else None

                existing = self.search_users(query=email)
                if existing.get("total", 0) == 0:
                    self.create_user(name, email, department=dept, notify=False)
                    synced += 1
                else:
                    user = existing["users"][0]
                    if user.get("department") != dept:
                        user["department"] = dept
                        self.session.put(
                            f"{self.db_url}/users/{user['id']}",
                            json=user,
                            timeout=self.timeout
                        )
                        synced += 1
        finally:
            conn.unbind()

        return synced


def validate_password(password: str) -> bool:
    if len(password) < 8:
        return False
    if not re.search(r"[A-Z]", password):
        return False
    if not re.search(r"[a-z]", password):
        return False
    if not re.search(r"\d", password):
        return False
    if not re.search(r"[!@#$%^&*]", password):
        return False
    return True


def hash_password(password: str) -> str:
    salt = os.urandom(32)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 260_000)
    return salt.hex() + ":" + key.hex()


def verify_password(password: str, stored: str) -> bool:
    salt_hex, key_hex = stored.split(":")
    salt = bytes.fromhex(salt_hex)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 260_000)
    return key.hex() == key_hex


def process_user_import(file_path: str, manager: UserManager) -> dict:
    results = {"created": 0, "errors": [], "skipped": 0}

    with open(file_path, "r") as f:
        data = json.load(f)

    for i, record in enumerate(data):
        try:
            name = record.get("name")
            email = record.get("email")
            role = record.get("role", "user")

            if not name or not email:
                results["errors"].append(f"Row {i}: missing name or email")
                continue

            existing = manager.search_users(query=email)
            if existing.get("total", 0) > 0:
                results["skipped"] += 1
                continue

            manager.create_user(name, email, role=role)
            results["created"] += 1

        except Exception as e:
            results["errors"].append(f"Row {i}: {str(e)}")

    return results
