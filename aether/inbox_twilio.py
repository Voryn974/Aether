"""One read-only Twilio Messages page per refresh, with local channel checks."""

from __future__ import annotations

import base64
import re
from collections.abc import Callable
from datetime import UTC
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

from .inbox_remote import _get

_ACCOUNT = re.compile(r"AC[0-9a-fA-F]{32}(?: \+[1-9][0-9]{6,14})?")
# Printable ASCII except spaces and the SID/secret separator.
_KEY_PAIR = re.compile(r"SK[0-9a-fA-F]{32}:[!-9;-~]{16,128}")
_MESSAGE_ID = re.compile(r"(?:SM|MM)[0-9a-fA-F]{32}")
_ADDRESSES = {
    "whatsapp": re.compile(r"whatsapp:\+[1-9][0-9]{6,14}"),
    "sms": re.compile(r"(?:\+[1-9][0-9]{6,14}|[0-9]{3,6})"),
}
_LABELS = {"whatsapp": "WhatsApp Business", "sms": "SMS"}
_UNSAFE_TEXT = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]"
)
_TEXT_LIMIT = 16_000


def validate_twilio(service: str, token: str, channel: str, limit: int) -> None:
    """Check input locally. Only the provider can verify a key's actual permissions."""
    if type(service) is not str or service not in _LABELS:
        raise ValueError("Choose WhatsApp Business or SMS.")
    if type(token) is not str or not _KEY_PAIR.fullmatch(token):
        raise ValueError("Check the Twilio API key SID and its secret.")
    if type(channel) is not str or not _ACCOUNT.fullmatch(channel):
        raise ValueError(
            "Check the Twilio Account SID and optional receiving number (+country code)."
        )
    if type(limit) is not int or not 1 <= limit <= 30:
        raise ValueError("Choose between 1 and 30 recent messages.")


def _date(value: object) -> str:
    if type(value) is not str or len(value) > 64 or not value.isprintable():
        return ""
    try:
        instant = parsedate_to_datetime(value)
        return instant.astimezone(UTC).isoformat() if instant.tzinfo else ""
    except (ValueError, TypeError, OverflowError):
        return ""


def _in_scope(row: object, service: str, account: str, recipient: str) -> bool:
    if type(row) is not dict or row.get("direction") != "inbound":
        return False
    owner = row.get("account_sid")
    if type(owner) is not str or owner.lower() != account.lower():
        return False
    sid = row.get("sid")
    if type(sid) is not str or not _MESSAGE_ID.fullmatch(sid):
        return False
    for key in ("from", "to"):
        address = row.get(key)
        if type(address) is not str or not _ADDRESSES[service].fullmatch(address):
            return False
    if recipient and row["to"] != recipient:
        return False
    if service == "sms" and (not sid.startswith("SM") or row.get("num_media", "0") not in ("0", 0)):
        return False
    return True


def fetch_twilio(
    service: str, token: str, channel: str, limit: int, cancelled: Callable[[], bool]
) -> dict:
    """Return only plain message fields. Never follow paging links or media locations."""
    validate_twilio(service, token, channel, limit)
    if cancelled():
        raise ValueError("Stopped.")
    account, _, number = channel.partition(" ")
    query = {"PageSize": str(limit)}
    recipient = ""
    if number:
        recipient = ("whatsapp:" if service == "whatsapp" else "") + number
        query["To"] = recipient
    path = f"/2010-04-01/Accounts/{account}/Messages.json?{urlencode(query)}"
    auth = "Basic " + base64.b64encode(token.encode("ascii")).decode("ascii")
    response = _get("api.twilio.com", path, auth, cancelled)
    if cancelled():
        raise ValueError("Stopped.")
    page = response.get("messages") if type(response) is dict else None
    if type(page) is not list or len(page) > limit:
        raise ValueError("Twilio returned an unexpected message list.")

    seen = set()
    messages = []
    warnings = []
    for row in page:
        if not _in_scope(row, service, account, recipient):
            continue
        sid = row["sid"]
        body = row.get("body")
        if sid in seen or type(body) is not str:
            continue
        text = _UNSAFE_TEXT.sub("", body.replace("\r\n", "\n").replace("\r", "\n")).strip()
        if not text:
            continue
        if len(text) > _TEXT_LIMIT and not warnings:
            warnings.append("Long messages were shortened to 16,000 characters.")
        seen.add(sid)
        messages.append(
            {
                "id": sid,
                "sender": row["from"].removeprefix("whatsapp:"),
                "subject": "",
                "source": _LABELS[service],
                "date": _date(row.get("date_sent")) or _date(row.get("date_created")),
                "text": text[:_TEXT_LIMIT],
            }
        )
    if cancelled():
        raise ValueError("Stopped.")
    return {"messages": messages, "warnings": warnings}
