"""Read-only inbox adapters. Every outbound GET is bound to one exact HTTPS API."""

from __future__ import annotations

import base64
import binascii
import html
import http.client
import json
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from .direct_https import DirectError, check
from .direct_https import DirectHTTPS as _DirectHTTPS
from .network_monitor import destination

_BODY_LIMIT = 2 * 1024 * 1024
_REQUEST_LIMIT = 20
_LIMIT = r"(?:[1-9]|[12][0-9]|30)"
_CHANNEL = r"[CG][A-Z0-9]{7,31}"
_SNOWFLAKE = r"[1-9][0-9]{15,19}"
_GMAIL_ID = r"[0-9a-fA-F]{1,64}"
_GOOGLE = "gmail.googleapis.com"
_GRAPH = "graph.microsoft.com"
_SLACK = "slack.com"
_DISCORD = "discord.com"
_TWILIO = "api.twilio.com"
_GMAIL_LIST = "/gmail/v1/users/me/messages?labelIds=INBOX&fields=messages(id)&maxResults="
_GMAIL_DETAIL = "/gmail/v1/users/me/messages/"
_GMAIL_FORMAT = "?format=full"
_OUTLOOK_LIST = (
    "/v1.0/me/mailFolders/inbox/messages?"
    "$select=id,from,subject,receivedDateTime,body,bodyPreview&$orderby=receivedDateTime%20desc&$top="
)
_SLACK_HISTORY = "/api/conversations.history?channel="
_DISCORD_HISTORY = "/api/v10/channels/"
_PATHS = {
    _GOOGLE: re.compile(
        rf"{re.escape(_GMAIL_LIST)}{_LIMIT}|{re.escape(_GMAIL_DETAIL)}{_GMAIL_ID}{re.escape(_GMAIL_FORMAT)}"
    ),
    _GRAPH: re.compile(rf"{re.escape(_OUTLOOK_LIST)}{_LIMIT}"),
    _SLACK: re.compile(rf"{re.escape(_SLACK_HISTORY)}{_CHANNEL}&limit=(?:[1-9]|1[0-5])"),
    _DISCORD: re.compile(rf"{_DISCORD_HISTORY}{_SNOWFLAKE}/messages\?limit={_LIMIT}"),
    _TWILIO: re.compile(
        r"/2010-04-01/Accounts/AC[0-9a-fA-F]{32}/Messages\.json\?PageSize="
        + _LIMIT
        + r"(?:&To=(?:whatsapp%3A)?%2B[1-9][0-9]{6,14})?"
    ),
}
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,8192}={0,2}")
Cancelled = Callable[[], bool]


class _InboxError(DirectError):
    """Only fixed, safe explanations may reach the user."""


class _MessageUnavailable(_InboxError):
    """One Gmail message may be too large or removed between list and detail."""


def _read(response, cancelled: Cancelled, deadline: float) -> dict | list:
    if response.status in (401, 403):
        raise _InboxError("Access denied. Check the token, permissions and service account.")
    if response.status == 429:
        raise _InboxError("Service rate limit reached. Wait before reconnecting.")
    if response.status == 404:
        raise _MessageUnavailable(
            "The inbox or message is unavailable. Check access and channel details."
        )
    if response.status != 200:
        raise _InboxError("The inbox service could not complete this request.")
    if (
        response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
        != "application/json"
        or response.getheader("Content-Encoding", "identity").lower() != "identity"
    ):
        raise _InboxError("The inbox service returned an unsupported response format.")
    length = response.getheader("Content-Length")
    if length is not None and (
        not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > _BODY_LIMIT
    ):
        raise _MessageUnavailable("Inbox response exceeded the size limit. Request fewer messages.")
    data = bytearray()
    while True:
        check(cancelled, deadline)
        block = response.read1(min(65536, _BODY_LIMIT + 1 - len(data)))
        if not block:
            break
        data.extend(block)
        if len(data) > _BODY_LIMIT:
            raise _MessageUnavailable(
                "Inbox response exceeded the size limit. Request fewer messages."
            )
    if length is not None and len(data) != int(length):
        raise _InboxError("Incomplete inbox response. Try again later.")
    result = json.loads(data.decode("utf-8"))
    if not isinstance(result, (dict, list)):
        raise _InboxError("The inbox service returned an unexpected response.")
    return result


def _get(host: str, path: str, authorization: str, cancelled: Cancelled) -> dict | list:
    """One direct request. No proxies, redirects, cookies, retries or provider error text."""
    scheme = {_TWILIO: "Basic ", _DISCORD: "Bot "}.get(host, "Bearer ")
    if (
        host not in _PATHS
        or not _PATHS[host].fullmatch(path)
        or not authorization.startswith(scheme)
        or not _TOKEN.fullmatch(authorization[len(scheme) :])
    ):
        raise _InboxError("Invalid inbox endpoint or authorization.")
    deadline = time.monotonic() + _REQUEST_LIMIT
    check(cancelled, deadline)
    headers = {
        "Authorization": authorization,
        "User-Agent": "AetherDesktop/0.2",
        "Accept": "application/json",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if host == _GRAPH:
        headers["Prefer"] = 'outlook.body-content-type="text", IdType="ImmutableId"'
    try:
        connection = _DirectHTTPS(host, cancelled, deadline)
        try:
            destination(host)
            connection.connect()
            check(cancelled, deadline)
            connection.request("GET", path, headers=headers)
            with connection.getresponse() as response:
                result = _read(response, cancelled, deadline)
                check(cancelled, deadline)
                return result
        finally:
            connection.close()
    except DirectError:
        raise
    except (OSError, ValueError, http.client.HTTPException, RecursionError, OverflowError):
        raise _InboxError("The inbox service did not return a complete, valid response.") from None


# Strip control characters, unpaired surrogates and directional overrides. The UI
# also uses the resulting values as literal text, never links, markup or commands.
_UNSAFE = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]"
)
_TEXT_LIMIT = 16_000
_LABELS = {"gmail": "Gmail", "outlook": "Outlook", "slack": "Slack", "discord": "Discord"}
_TRUNCATED = "Long messages were shortened to 16,000 characters."
_PREVIEW = "Some emails have only a preview because no inline plain-text body was available."
_SKIPPED = "Some messages could not be read. They may be incomplete, unavailable or too large."


def validate_connection(service: str, token: str, channel: str, limit: int) -> None:
    """Check syntax locally. Access and scope must still be checked by the provider."""
    if type(service) is not str or service not in _LABELS:
        raise ValueError("Choose a supported inbox service.")
    if type(token) is not str or not _TOKEN.fullmatch(token):
        raise ValueError("Enter only the access token without spaces or authorization prefixes.")
    if type(limit) is not int or not 1 <= limit <= 30:
        raise ValueError("Choose between 1 and 30 recent messages.")
    if type(channel) is not str:
        raise ValueError("Check the channel ID.")
    if service in ("gmail", "outlook") and channel:
        raise ValueError("Email connections use the signed-in inbox. Leave the channel blank.")
    if service == "slack" and not re.fullmatch(_CHANNEL, channel):
        raise ValueError("Enter a Slack channel ID starting with C or G.")
    if service == "discord" and not re.fullmatch(_SNOWFLAKE, channel):
        raise ValueError("Enter the numeric Discord channel ID.")


def _string(value: object) -> str:
    return value if isinstance(value, str) else ""


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _clean(value: object) -> str:
    text = _string(value).replace("\r\n", "\n").replace("\r", "\n")
    return _UNSAFE.sub("", text).strip()


def _single(value: object, limit: int = 256) -> str:
    return " ".join(_clean(value).split())[:limit]


def _iso(value: object) -> str:
    text = _string(value)
    if not 1 <= len(text) <= 64:
        return ""
    try:
        date = datetime.fromisoformat(text)
        return date.astimezone(UTC).isoformat() if date.tzinfo else ""
    except (OverflowError, ValueError):
        return ""


def _gmail_date(value: object, header: str) -> str:
    if re.fullmatch(r"[0-9]{1,13}", _string(value)):
        return datetime.fromtimestamp(int(value) / 1000, UTC).isoformat()
    try:
        date = parsedate_to_datetime(header[:100])
        return date.astimezone(UTC).isoformat() if date.tzinfo else ""
    except (OverflowError, ValueError, TypeError):
        return ""


def _mime_headers(part: dict) -> dict[str, str]:
    raw = part.get("headers")
    result = {}
    if isinstance(raw, list):
        for entry in raw[:160]:
            header = _object(entry)
            key = _string(header.get("name")).lower()
            if key in {"from", "subject", "date", "content-disposition", "content-type"}:
                result.setdefault(key, _single(header.get("value"), 512))
    return result


def _gmail_text(payload: dict) -> str:
    """Read a bounded inline text/plain MIME alternative. Never fetch external parts."""
    pending = [(payload, 0)]
    for _ in range(128):
        if not pending:
            break
        part, depth = pending.pop()
        headers = _mime_headers(part)
        if part.get("filename") or headers.get("content-disposition", "").lower().startswith(
            "attachment"
        ):
            continue
        mime = _string(part.get("mimeType")).lower()
        if mime.startswith("multipart/"):
            children = part.get("parts")
            if depth < 8 and isinstance(children, list):
                pending.extend((_object(child), depth + 1) for child in reversed(children[:64]))
            continue
        if mime != "text/plain":
            continue
        body = _object(part.get("body"))
        data = _string(body.get("data"))
        if body.get("attachmentId") or not data:
            continue
        try:
            encoded = data + "=" * (-len(data) % 4)
            raw = base64.b64decode(encoded, altchars=b"-_", validate=True)
        except (binascii.Error, ValueError):
            continue
        # A sender cannot select arbitrary Python codecs.
        match = re.search(
            r'charset\s*=\s*["\']?([A-Za-z0-9_-]+)', headers.get("content-type", ""), re.I
        )
        encoding = match[1].lower() if match else "utf-8"
        if encoding not in {"utf-8", "utf8", "us-ascii", "windows-1252", "iso-8859-1"}:
            encoding = "utf-8"
        text = _clean(raw.decode(encoding, "replace"))
        if text:
            return text
    return ""


def _gmail(token: str, limit: int, cancelled: Cancelled, warnings: set[str], deadline: float):
    authorization = "Bearer " + token
    page = _get(_GOOGLE, _GMAIL_LIST + str(limit), authorization, cancelled)
    # With a fields mask, an empty Gmail inbox can serialize to an empty object.
    items = page.get("messages", []) if isinstance(page, dict) and not page.get("error") else None
    if not isinstance(items, list):
        raise _InboxError("Gmail did not return a message list.")
    seen = set()
    for item in items[:limit]:
        uid = _string(_object(item).get("id"))
        if not re.fullmatch(_GMAIL_ID, uid):
            warnings.add(_SKIPPED)
            continue
        if uid in seen:
            continue
        seen.add(uid)
        check(cancelled, deadline)
        try:
            message = _get(_GOOGLE, _GMAIL_DETAIL + uid + _GMAIL_FORMAT, authorization, cancelled)
        except _MessageUnavailable:
            warnings.add(_SKIPPED)
            continue
        if not isinstance(message, dict) or message.get("id") != uid:
            warnings.add(_SKIPPED)
            continue
        payload = _object(message.get("payload"))
        headers = _mime_headers(payload)
        body = _gmail_text(payload)
        if not body:
            body = html.unescape(_string(message.get("snippet")))
            warnings.add(_PREVIEW)
        yield (
            uid,
            headers.get("from"),
            headers.get("subject"),
            _gmail_date(message.get("internalDate"), headers.get("date", "")),
            body,
        )


def _outlook(token: str, limit: int, cancelled: Cancelled, warnings: set[str]):
    page = _get(_GRAPH, _OUTLOOK_LIST + str(limit), "Bearer " + token, cancelled)
    items = _object(page).get("value")
    if not isinstance(items, list):
        raise _InboxError("Outlook did not return a message list. Check mailbox read access.")
    for entry in items[:limit]:
        item = _object(entry)
        uid = _string(item.get("id"))
        if not re.fullmatch(r"[A-Za-z0-9_+/-]{1,1024}={0,2}", uid):
            warnings.add(_SKIPPED)
            continue
        sender = _object(_object(item.get("from")).get("emailAddress"))
        body = _object(item.get("body"))
        content = (
            _clean(body.get("content"))
            if _string(body.get("contentType")).lower() == "text"
            else ""
        )
        if not content:
            content = item.get("bodyPreview")
            warnings.add(_PREVIEW)
        yield (
            uid,
            sender.get("address") or sender.get("name"),
            item.get("subject"),
            _iso(item.get("receivedDateTime")),
            content,
        )


def _slack(token: str, channel: str, limit: int, cancelled: Cancelled, warnings: set[str]):
    if limit > 15:
        warnings.add("Slack history is limited to the latest 15 messages per refresh.")
    path = f"{_SLACK_HISTORY}{channel}&limit={min(limit, 15)}"
    page = _object(_get(_SLACK, path, "Bearer " + token, cancelled))
    items = page.get("messages")
    if page.get("ok") is not True or not isinstance(items, list):
        raise _InboxError(
            "Slack could not read this channel. Check the token, scopes and membership."
        )
    for entry in items[: min(limit, 15)]:
        item = _object(entry)
        timestamp = _string(item.get("ts"))
        if item.get("type") != "message" or not re.fullmatch(r"[0-9]{1,10}\.[0-9]{1,9}", timestamp):
            continue
        yield (
            channel + ":" + timestamp,
            item.get("user") or item.get("bot_id") or item.get("username"),
            "",
            datetime.fromtimestamp(float(timestamp), UTC).isoformat(),
            item.get("text"),
        )


def _discord(token: str, channel: str, limit: int, cancelled: Cancelled, warnings: set[str]):
    path = f"{_DISCORD_HISTORY}{channel}/messages?limit={limit}"
    items = _get(_DISCORD, path, "Bot " + token, cancelled)
    if not isinstance(items, list):
        raise _InboxError("Discord did not return a message list. Check the bot and channel.")
    for entry in items[:limit]:
        item = _object(entry)
        uid = _string(item.get("id"))
        if not re.fullmatch(_SNOWFLAKE, uid) or item.get("channel_id") != channel:
            warnings.add(_SKIPPED)
            continue
        author = _object(item.get("author"))
        content = _clean(item.get("content"))
        if not content:
            warnings.add(
                "Discord omitted text. Check the bot's Message Content permission. Attachments are skipped."
            )
            continue
        yield (
            uid,
            author.get("username") or author.get("global_name"),
            "",
            _iso(item.get("timestamp")),
            content,
        )


def fetch_messages(
    service: str, token: str, channel: str, limit: int, cancelled: Cancelled
) -> dict:
    """One bounded read of recent messages. The caller controls permission and polling."""
    validate_connection(service, token, channel, limit)
    deadline = time.monotonic() + 60
    check(cancelled, deadline)
    warnings: set[str] = set()
    if service == "gmail":
        rows = _gmail(token, limit, cancelled, warnings, deadline)
    elif service == "outlook":
        rows = _outlook(token, limit, cancelled, warnings)
    elif service == "slack":
        rows = _slack(token, channel, limit, cancelled, warnings)
    else:
        rows = _discord(token, channel, limit, cancelled, warnings)
    messages = []
    seen = set()
    for uid, sender, subject, date, body in rows:
        check(cancelled, deadline)
        if uid in seen:
            continue
        text = _clean(body)
        title = _single(subject, 512)
        if not text and not title:
            warnings.add(_SKIPPED)
            continue
        if len(text) > _TEXT_LIMIT:
            warnings.add(_TRUNCATED)
        messages.append(
            {
                "id": uid,
                "source": _LABELS[service],
                "sender": _single(sender) or "Unknown sender",
                "subject": title,
                "date": date,
                "text": text[:_TEXT_LIMIT],
            }
        )
        seen.add(uid)
    check(cancelled, deadline)
    return {"messages": messages, "warnings": sorted(warnings)}
