"""Read-only Linear issue import. No descriptions or comments leave the client."""

import hashlib
import json
import os
import re
import urllib.request
from urllib.error import URLError


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


_FIELDS = "id identifier title updatedAt archivedAt state { type } team { key }"


def _read(query, **variables):
    key = os.environ.get("LINEAR_API_KEY", "").strip()
    if not key:
        raise ValueError("Set LINEAR_API_KEY for Kaos and restart it to read Linear issues.")
    try:
        req = urllib.request.Request(
            "https://api.linear.app/graphql",
            data=json.dumps(dict(query=query, variables=variables)).encode(),
            headers={"Authorization": key, "Content-Type": "application/json"},
        )
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=12) as response:
            result = json.loads(response.read(2_000_000))
        if result.get("errors") or not result.get("data"):
            raise ValueError()
        return result["data"]
    except (URLError, OSError, ValueError, AttributeError) as exc:
        raise ValueError("Linear request failed. Check access and try again.") from exc


def _ticket(repo, data):
    if (
        not data
        or data.get("archivedAt")
        or data["state"]["type"] not in ("backlog", "unstarted", "started", "triage")
    ):
        raise ValueError("Choose an active Linear issue.")
    return dict(
        provider="linear",
        repo=repo,
        number=data["identifier"],
        uid=data["id"],
        revision=hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
    )


def issues(repo, team):
    if not isinstance(team, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,31}", team):
        raise ValueError("Enter a Linear team key, for example ENG.")
    items = _read(
        """query Inbox($team:String!){
        issues(first:50,orderBy:updatedAt,filter:{team:{key:{eq:$team}},state:{type:{in:["backlog","unstarted","started","triage"]}}}){
            nodes { """
        + _FIELDS
        + """ }
        }}""",
        team=team,
    )["issues"]["nodes"]
    return [
        dict(_ticket(repo, item), title=item["title"][:180])
        for item in items
        if item["team"]["key"] == team
    ]


def verify(repo, issue):
    uid = issue.get("uid")
    if not isinstance(uid, str) or not re.fullmatch(r"[a-fA-F0-9-]{36}", uid):
        raise ValueError("Choose an issue from Linear.")
    item = _read("query Issue($id:String!){issue(id:$id){" + _FIELDS + "}}", id=uid)["issue"]
    ticket = _ticket(repo, item)
    if any(issue.get(k) != v for k, v in ticket.items()):
        raise ValueError("Issue changed. Refresh issues and review the request again.")
    return ticket
