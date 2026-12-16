"""Poll GitHub or selected Linear keys for an owner-approved regression. Never use ticket content as a task."""

from __future__ import annotations

from collections import deque
from copy import deepcopy
import re
from urllib.parse import quote

from kaos.harness import budget, hostos, intake, linear
from kaos.harness.factory import Factory
from kaos.harness.factory_queue import Queue, seal
from kaos.harness.workspace import Workspace


class Watch:
    def __init__(self, service, plan, label, mode, ceiling, *, linear_keys=()):
        self.keys = deque(dict.fromkeys(linear.issue_key(k) for k in linear_keys))
        if (self.keys and label is not None) or (not self.keys and label is None):
            raise ValueError("Select one GitHub --label or one or more --linear KEY options.")
        if not self.keys and (
            not isinstance(label, str)
            or not re.fullmatch(r"[\w .:-]{1,60}", label)
            or label != label.strip()
        ):
            raise ValueError("Choose a valid GitHub issue label.")
        if (
            not isinstance(plan, dict)
            or not plan.get("acceptance")
            or not plan.get("assignments")
            or plan.get("issue")
        ):
            raise ValueError("Use a trusted, unlinked plan with an acceptance test.")
        if not budget.from_config(service.config, ceiling)["conversation"]:
            raise ValueError("Supply a limit per issue.")
        self.queue = Queue(service)
        self.plan = deepcopy(plan)
        self.label = label
        self.mode = mode
        self.ceiling = ceiling
        self.page = 1
        with Workspace(plan["cwd"], strict=not hostos.is_windows(), network=False) as ws:
            Factory._validate_root(ws)
            self.repo = intake.repository(ws.root)
            self.scope = ws.scope
            self.plan["cwd"] = str(ws.root)
            self.head = intake._git(ws.root, "rev-parse", "HEAD")
            if intake._git(ws.root, "status", "--porcelain", "--untracked-files=all"):
                raise ValueError("Start with a clean checkout.")
            self.approved = seal(
                service, ws, ws.snapshot("approve issue watch"), mode, self.plan["assignments"]
            )

    def _enqueue(self, ticket):
        data = dict(self.plan, issue=dict(ticket, head=self.head))
        row = self.queue.add(
            data, self.mode, self.ceiling, approved=self.approved, once_per_issue=True
        )
        if row:
            return dict(number=ticket["number"], job=row["id"])
        return None

    def poll(self):
        # Do not refetch the ticket, default branch and repo for every old
        # report. Queue.add still checks duplicates under its write lock.
        with self.queue.transaction() as rows:
            seen = {
                (issue.get("number"), issue.get("revision"))
                for row in rows.values()
                if row["scope"] == self.scope
                and (issue := row["plan"].get("issue"))
                and issue.get("repo") == self.repo
            }
        if self.keys:
            # Rotate the first key so activity on one issue cannot starve another.
            for _ in range(len(self.keys)):
                key = self.keys[0]
                self.keys.rotate(-1)
                ticket = linear.ticket(self.repo, key, watch=True)
                if ticket and (key, ticket["revision"]) not in seen:
                    if item := self._enqueue(ticket):
                        return item
            return None
        query = (
            f"repos/{self.repo}/issues?state=open&sort=created&direction=asc"
            f"&labels={quote(self.label, safe='')}&per_page=50"
        )
        for _ in range(5):
            raw = intake._gh(f"{query}&page={self.page}")
            if not isinstance(raw, list):
                raise ValueError("Unexpected issue list. Check GitHub access.")
            for issue in raw:
                if (
                    issue.get("state") != "open"
                    or "pull_request" in issue
                    or issue.get("locked")
                    or issue.get("assignees")
                    or self.label not in [v.get("name") for v in issue.get("labels", [])]
                ):
                    continue
                ticket = intake._ticket(self.repo, issue)
                if (ticket["number"], ticket["revision"]) in seen:
                    continue
                if item := self._enqueue(ticket):
                    self.page = 1
                    return item
            if len(raw) < 50:
                self.page = 1
                break
            self.page += 1
        return None
