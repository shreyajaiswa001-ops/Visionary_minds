"""
NoticeX Web Push Service

Stores browser push subscriptions and sends standards-based Web Push
notifications through the browser's push service.

The private VAPID key is generated locally on first use and is intentionally
kept out of source control.
"""

import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import requests
from cryptography.hazmat.primitives import serialization
from webpush import VAPID, WebPush, WebPushSubscription

from database import get_db


ROOT_DIR = Path(__file__).resolve().parent
PRIVATE_KEY_FILE = ROOT_DIR / "vapid_private.pem"
PUBLIC_KEY_FILE = ROOT_DIR / "vapid_public.pem"
PUBLIC_APP_KEY_FILE = ROOT_DIR / "vapid_public_key.txt"

# This is the VAPID contact address, not the destination of the notification.
VAPID_SUBSCRIBER = os.getenv("NOTICEX_VAPID_SUBSCRIBER", "notifications@noticex.app")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _application_server_key(public_pem: bytes) -> str:
    public_key = serialization.load_pem_public_key(public_pem)
    return VAPID.get_application_server_key(public_key)


def ensure_vapid_keys() -> None:
    """Create the local VAPID key pair once, then reuse it."""
    if PRIVATE_KEY_FILE.exists() and PUBLIC_KEY_FILE.exists():
        if not PUBLIC_APP_KEY_FILE.exists():
            PUBLIC_APP_KEY_FILE.write_text(
                _application_server_key(PUBLIC_KEY_FILE.read_bytes()),
                encoding="utf-8",
            )
        return

    private_pem, public_pem, application_server_key = VAPID.generate_keys()
    PRIVATE_KEY_FILE.write_bytes(private_pem)
    PUBLIC_KEY_FILE.write_bytes(public_pem)
    PUBLIC_APP_KEY_FILE.write_text(application_server_key, encoding="utf-8")


def ensure_push_table() -> None:
    """Add the subscription table without changing existing NoticeX data."""
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                endpoint TEXT UNIQUE NOT NULL,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.commit()


# Make the service ready as soon as the backend imports it.
ensure_vapid_keys()
ensure_push_table()


def get_public_key() -> str:
    """Return the browser-facing VAPID application server key."""
    ensure_vapid_keys()
    return PUBLIC_APP_KEY_FILE.read_text(encoding="utf-8").strip()


def save_subscription(subscription: Dict[str, Any]) -> None:
    if not isinstance(subscription, dict):
        raise ValueError("A push subscription object is required.")

    endpoint = str(subscription.get("endpoint") or "").strip()
    keys = subscription.get("keys") or {}
    p256dh = str(keys.get("p256dh") or "").strip()
    auth = str(keys.get("auth") or "").strip()

    if not endpoint.startswith(("https://", "http://")) or not p256dh or not auth:
        raise ValueError("A valid push endpoint and both subscription keys are required.")

    now = _now_iso()
    with get_db() as conn:
        conn.execute("""
            INSERT INTO push_subscriptions (endpoint, p256dh, auth, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(endpoint) DO UPDATE SET
                p256dh = excluded.p256dh,
                auth = excluded.auth,
                updated_at = excluded.updated_at
        """, (endpoint, p256dh, auth, now, now))
        conn.commit()


def delete_subscription(endpoint: str) -> None:
    endpoint = str(endpoint or "").strip()
    if not endpoint:
        return
    with get_db() as conn:
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
        conn.commit()


def list_subscriptions() -> List[Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute("""
            SELECT id, endpoint, p256dh, auth, created_at, updated_at
            FROM push_subscriptions
            ORDER BY id DESC
        """).fetchall()
    return [dict(row) for row in rows]


def subscription_count() -> int:
    with get_db() as conn:
        row = conn.execute("SELECT COUNT(*) AS total FROM push_subscriptions").fetchone()
    return int(row["total"] if row else 0)


def _web_push_client() -> WebPush:
    ensure_vapid_keys()
    return WebPush(
        private_key=PRIVATE_KEY_FILE,
        public_key=PUBLIC_KEY_FILE,
        subscriber=VAPID_SUBSCRIBER,
        ttl=3600,
        # Keep the VAPID token short-lived. This also tolerates local clock
        # skew relative to the browser push service.
        expiration=60 * 60,
    )


def send_push(
    title: str,
    body: str,
    url: str = "/",
    tag: str = "",
    notice_id: str = "",
) -> Dict[str, int]:
    """Send one notification to every stored subscription."""
    subscriptions = list_subscriptions()
    result = {
        "subscriptions": len(subscriptions),
        "sent": 0,
        "failed": 0,
        "removed": 0,
    }
    if not subscriptions:
        return result

    client = _web_push_client()
    payload = {
        "title": title,
        "body": body,
        "url": url or "/",
        "tag": tag or f"noticex-{uuid.uuid4().hex}",
        "noticeId": notice_id or "",
    }

    for row in subscriptions:
        endpoint = row["endpoint"]
        try:
            subscription = WebPushSubscription(
                endpoint=endpoint,
                keys={
                    "p256dh": row["p256dh"],
                    "auth": row["auth"],
                },
            )
            message = client.get(payload, subscription)
            response = requests.post(
                endpoint,
                data=message.encrypted,
                headers=message.headers,
                timeout=10,
            )

            if response.status_code in (200, 201, 202):
                result["sent"] += 1
            elif response.status_code in (404, 410):
                # The browser revoked or replaced this subscription.
                delete_subscription(endpoint)
                result["removed"] += 1
            else:
                result["failed"] += 1
                print(
                    f"[NoticeX Push] Push service returned {response.status_code} "
                    f"for subscription #{row['id']}: {response.text[:200]}"
                )
        except Exception as exc:
            result["failed"] += 1
            print(f"[NoticeX Push] Could not deliver notification: {exc}")

    return result


def send_push_later(delay_seconds: int, **kwargs: Any) -> None:
    """Schedule a push without blocking the HTTP request."""
    timer = threading.Timer(max(0, int(delay_seconds)), send_push, kwargs=kwargs)
    timer.daemon = True
    timer.start()


def notify_new_message(
    group_name: str,
    sender_name: str,
    text: str,
    message_id: int,
    attachment_name: str = "",
) -> None:
    """Queue the push for a newly ingested demo-messenger message."""
    preview = re.sub(r"\s+", " ", str(text or attachment_name or "New message received")).strip()
    if len(preview) > 170:
        preview = f"{preview[:167].rstrip()}..."

    title = f"New message from {group_name or 'NoticeX'}"
    body = f"{sender_name}: {preview}" if sender_name else preview

    def _worker() -> None:
        try:
            send_push(
                title=title,
                body=body,
                url="/",
                tag=f"noticex-msg-{message_id}",
                notice_id=f"msg-notice-{message_id}",
            )
        except Exception as exc:
            print(f"[NoticeX Push] New-message notification failed: {exc}")

    threading.Thread(target=_worker, daemon=True).start()
