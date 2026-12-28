"""A fake Google for tests: the sign-in endpoints and a small Calendar API, with no network."""

import base64
import hashlib
import json
import re
import urllib.parse
import uuid

from apps.departments.calendars import google_api as api


class FakeGoogle:
    def __init__(self):
        self.version = 0
        self.events: dict = {}
        self.calendars: dict = {}
        self.revoked: list = []
        self.refresh_valid = {"rt-1"}
        self.calls: list = []
        self.fail: list = []  # statuses to answer with, once each, before anything else
        self.expire_sync = False
        self.challenge = ""
        self.scope_given = api.SCOPE
        self.give_refresh = True
        self.hosts_seen: set = set()

    # -- the one function the app calls instead of the network ---------------------------------------------------------------
    def send(self, method, url, headers, body):
        parts = urllib.parse.urlsplit(url)
        assert parts.scheme == "https" and parts.hostname in api.HOSTS, url
        self.hosts_seen.add(parts.hostname)
        self.calls.append((method, parts.path))
        if self.fail:
            return self.fail.pop(0), {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}
        if parts.hostname == "oauth2.googleapis.com":
            return self._oauth(parts.path, urllib.parse.parse_qs((body or b"").decode()))
        assert headers["Authorization"].startswith("Bearer at-")
        return self._calendar(method, parts, headers, json.loads(body) if body else None)

    def _oauth(self, path, form):
        form = {k: v[0] for k, v in form.items()}
        if path == "/revoke":
            self.revoked.append(form["token"])
            self.refresh_valid.discard(form["token"])
            return 200, {}
        if form["grant_type"] == "authorization_code":
            verifier = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).decode().rstrip("=")
            if form["code"] != "good-code" or verifier != self.challenge:
                return 400, {"error": "invalid_grant"}
            out = {"access_token": "at-1", "expires_in": 3600, "scope": self.scope_given}
            if self.give_refresh:
                out["refresh_token"] = "rt-1"
            return 200, out
        if form["refresh_token"] not in self.refresh_valid:
            return 400, {"error": "invalid_grant"}
        return 200, {"access_token": "at-2", "expires_in": 3600}

    def _calendar(self, method, parts, headers, body):
        path = parts.path.removeprefix("/calendar/v3")
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()}
        if path == "/calendars" and method == "POST":
            cid = "cal-" + uuid.uuid4().hex[:8]
            self.calendars[cid] = body
            return 200, {"id": cid, **body}
        m = re.fullmatch(r"/calendars/([^/]+)(?:/events(?:/([^/]+))?)?", path)
        cid, eid = m.group(1), m.group(2)
        if cid not in self.calendars:
            return 404, {"error": {"errors": [{"reason": "notFound"}]}}
        if not path.endswith("/events") and eid is None:
            if method == "DELETE":
                del self.calendars[cid]
                return 204, {}
            return 200, {"id": cid, **self.calendars[cid]}
        return self._events(method, eid, query, headers, body)

    def _events(self, method, eid, query, headers, body):
        if method == "GET":
            token = query.get("syncToken")
            if token and self.expire_sync:
                self.expire_sync = False
                return 410, {"error": {"errors": [{"reason": "fullSyncRequired"}]}}
            since = int(token.removeprefix("sync-")) if token else -1
            items = [self.public(e) for e in self.events.values() if e["_v"] > since and (token or e["status"] != "cancelled" or query.get("showDeleted"))]
            return 200, {"items": items, "nextSyncToken": f"sync-{self.version}"}
        if method == "POST":
            if body["id"] in self.events:
                return 409, {"error": {"errors": [{"reason": "duplicate"}]}}
            return 200, self.public(self._store(body["id"], body))
        if eid not in self.events:
            return 404, {"error": {"errors": [{"reason": "notFound"}]}}
        if method == "PUT":
            if headers.get("If-Match") and headers["If-Match"] != self.events[eid]["etag"]:
                return 412, {"error": {"errors": [{"reason": "conditionNotMet"}]}}
            return 200, self.public(self._store(eid, body))
        self.user_delete(eid)
        return 204, {}

    # -- the person, working in Google -----------------------------------------------------------------------------------------
    def _store(self, eid, body):
        self.version += 1
        self.events[eid] = {"status": "confirmed", **body, "id": eid, "_v": self.version, "etag": f'"{self.version}"'}
        return self.events[eid]

    @staticmethod
    def public(event):
        if event["status"] == "cancelled":
            return {"id": event["id"], "status": "cancelled"}
        return {k: v for k, v in event.items() if k != "_v"}

    def user_edit(self, eid, **changes):
        self._store(eid, {**self.events[eid], **changes})

    def user_add(self, summary="New thing", start="2027-01-05T09:00:00+00:00", end="2027-01-05T10:00:00+00:00", **extra):
        eid = uuid.uuid4().hex
        self._store(eid, {"summary": summary, "start": {"dateTime": start}, "end": {"dateTime": end}, **extra})
        return eid

    def user_delete(self, eid):
        self._store(eid, {"id": eid, "status": "cancelled"})

    def writes(self):
        return [c for c in self.calls if c[0] != "GET"]

    def only_event(self):
        (event,) = [e for e in self.events.values() if e["status"] != "cancelled"]
        return event
