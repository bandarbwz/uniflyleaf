"""Local pending-request storage. Uploads never become active university sources."""

import hashlib
import os
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

CITY_ID = "city-university-malaysia"
MAX_UPLOAD = 5 * 1024 * 1024


def universities():
    """Only the reviewed launch university is available for questions."""
    return [{"id": CITY_ID, "name": "City University Malaysia", "status": "active"}]


class RequestStore:
    """Persist quarantined submissions locally, with explicit storage ceilings."""

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.database = self.root / "requests.sqlite3"
        with sqlite3.connect(self.database) as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS requests (
                id TEXT PRIMARY KEY, university_name TEXT NOT NULL,
                website TEXT NOT NULL, edition TEXT NOT NULL,
                sha256 TEXT NOT NULL, byte_count INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending_review',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        os.chmod(self.database, 0o600)

    def submit(self, name, website, edition, handbook):
        """Validate metadata, quarantine bytes, and return only a receipt."""
        for value, maximum in [(name, 160), (website, 500), (edition, 100)]:
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise ValueError(
                    "Provide a university name, official URL and edition within the limits."
                )
            if any(ord(c) < 32 for c in value):
                raise ValueError("Metadata must not contain control characters.")
        url = urlsplit(website)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError("Use an HTTPS university URL without credentials.")
        if not isinstance(handbook, bytes) or not 0 < len(handbook) <= MAX_UPLOAD:
            raise ValueError("Handbook must be between 1 byte and 5 MiB.")
        if not handbook.startswith(b"%PDF-"):
            raise ValueError("Upload a PDF handbook.")
        # A signature is not a security scan or proof of a valid PDF. Review is mandatory.
        identity = str(uuid4())
        destination = self.root / f"{identity}.pdf"
        connection = sqlite3.connect(self.database, timeout=10)
        try:
            connection.execute("BEGIN IMMEDIATE")
            count, size = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(byte_count), 0) FROM requests"
            ).fetchone()
            if count >= 100 or size + len(handbook) > 100 * 1024 * 1024:
                raise ValueError("Local request storage is full; contact the administrator.")
            with os.fdopen(
                os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
            ) as stream:
                stream.write(handbook)
            connection.execute(
                "INSERT INTO requests(id, university_name, website, edition, sha256, byte_count) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    identity,
                    name.strip(),
                    website.strip(),
                    edition.strip(),
                    hashlib.sha256(handbook).hexdigest(),
                    len(handbook),
                ),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            destination.unlink(missing_ok=True)
            raise
        finally:
            connection.close()
        return {
            "request_id": identity,
            "status": "pending_review",
            "university_activated": False,
            "message": "Received for review. The uploaded handbook is not yet trusted or searchable.",
        }
