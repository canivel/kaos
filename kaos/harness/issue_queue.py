"""Poll GitHub for an owner-approved regression. Never use ticket content as a task."""

from __future__ import annotations

import re
from urllib.parse import quote

from kaos.harness import budget, hostos, intake
from kaos.harness.factory import Factory
from kaos.harness.factory_queue import Queue, seal
from kaos.harness.workspace import Workspace


class Watch:
    def __init__(self, service, plan, label, mode, ceiling):
        if (
            not isinstance(label, str)
            or not re.fullmatch(r"[\w .:-]{1,60}", label)
            or label != label.strip()
            or not isinstance(plan, dict)
            or not plan.get("acceptance")
            or not plan.get("assignments")
            or plan.get("issue")
        ):
            raise ValueError("Use one label and a trusted, unlinked plan with an acceptance test.")
        if not budget.from_config(service.config, ceiling)["conversation"]:
            raise ValueError("Supply a limit per issue.")
        self.queue = Queue(service)
        self.plan = plan.copy()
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
                service, ws, ws.snapshot("approve issue watch"), mode, plan["assignments"]
            )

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
                data = dict(self.plan, issue=dict(ticket, head=self.head))
                row = self.queue.add(
                    data, self.mode, self.ceiling, approved=self.approved, once_per_issue=True
                )
                if row:
                    self.page = 1
                    return dict(number=ticket["number"], job=row["id"])
            if len(raw) < 50:
                self.page = 1
                break
            self.page += 1
        return None
