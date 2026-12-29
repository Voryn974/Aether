"""Session connections. Only explicit app actions can create a read-only source.

All public methods are called under the Workspace lock. Polling is driven by
the desktop, with the minimum interval and credentials enforced here.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field

from . import inbox_remote, inbox_twilio

SERVICES = {
    "gmail": "Gmail",
    "outlook": "Outlook",
    "whatsapp": "WhatsApp Business",
    "sms": "SMS",
    "slack": "Slack",
    "discord": "Discord",
}


@dataclass
class Connection:
    service: str
    token: str = field(repr=False)
    channel: str = field(repr=False)
    interval: int
    limit: int
    next_poll: float = 0
    job_id: str = ""

    def fetch(self, report, cancelled) -> dict:
        if cancelled():
            raise ValueError("Stopped.")
        read = (
            inbox_twilio.fetch_twilio
            if self.service in ("whatsapp", "sms")
            else inbox_remote.fetch_messages
        )
        report(0, "Checking " + SERVICES[self.service] + "…")
        return read(self.service, self.token, self.channel, self.limit, cancelled)


class Inbox:
    def __init__(self, jobs):
        self.jobs = jobs
        self._connections: dict[str, Connection] = {}

    def connect(self, p):
        if len(self._connections) >= 8:
            raise ValueError("Disconnect a source before adding another.")
        service = p.get("service")
        if not isinstance(service, str) or service not in SERVICES or p.get("confirm") != service:
            raise ValueError("Review the selected service before connecting.")
        token, channel = p.get("token"), p.get("channel", "")
        interval, limit = p.get("interval"), p.get("limit")
        if type(interval) is not int or interval not in (0, 60, 120, 300, 600):
            raise ValueError("Choose a refresh interval.")
        if not isinstance(token, str) or not isinstance(channel, str):
            raise ValueError("Check the connection fields.")
        if service in ("whatsapp", "sms"):
            inbox_twilio.validate_twilio(service, token, channel, limit)
        else:
            inbox_remote.validate_connection(service, token, channel, limit)
        if any(
            (con.service, con.token, con.channel) == (service, token, channel)
            for con in self._connections.values()
        ):
            raise ValueError("This source is already connected.")
        uid = secrets.token_urlsafe(20)
        self._connections[uid] = Connection(service, token, channel, interval, limit)
        # No token, channel, account ID, or message contents in general state.
        return {"connection": uid, "service": service, "interval": interval, "limit": limit}

    def _get(self, p):
        uid = p.get("connection")
        if not isinstance(uid, str) or uid not in self._connections:
            raise ValueError("This connection has expired. Reconnect in Inbox.")
        return self._connections[uid]

    def poll(self, p):
        con = self._get(p)
        now = time.monotonic()
        self.jobs.prune()
        if con.job_id in self.jobs.tasks:
            raise ValueError("A refresh is already in progress.")
        manual = p.get("manual") is True
        if not manual and not con.interval:
            raise ValueError("Automatic refresh is off.")
        if now < con.next_poll:
            return {"after": max(1, int(con.next_poll - now + 0.99))}
        con.job_id = self.jobs.submit("inbox", "inbox", con.fetch)
        # A single recent page per interval. Slack history allows one request/minute.
        con.next_poll = now + max(60 if con.service == "slack" else 10, con.interval)
        return {"id": con.job_id}

    def status(self, p):
        con = self._get(p)
        if not con.job_id or p.get("id") != con.job_id:
            raise ValueError("Refresh this source again.")
        result = self.jobs.status(con.job_id)
        if result["status"] != "running":
            con.job_id = ""
        return result

    def disconnect(self, p):
        con = self._get(p)
        del self._connections[p["connection"]]
        con.token = ""
        con.channel = ""
        # The workspace lock keeps this check and removal atomic. A result
        # can expire between maintenance ticks, so an absent job is fine.
        job = self.jobs.tasks.get(con.job_id)
        if job is not None:
            if job.done:
                del self.jobs.tasks[con.job_id]
            else:
                job.stop.set()
        con.job_id = ""
        return {}

    def close(self):
        for uid in list(self._connections):
            self.disconnect({"connection": uid})
        self.jobs.revoke("inbox")
