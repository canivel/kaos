"""An opt-in private conversation bound to host callbacks for one project.

The bridge never reads an arbitrary run, parses a plan, or publishes a patch.
A host chooses its own local planning, amendment and cancellation workflows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import secrets
from typing import Callable

from kaos.harness.message_inbox import Delivery, summary


@dataclass(frozen=True)
class Review:
    request: Delivery
    ticket: str = field(repr=False)
    generation: str = field(repr=False)


class Conversation:
    def __init__(
        self, inbox, link, *, org, project, host, current: Callable, handlers=None, replies=False
    ):
        self.inbox, self.link = inbox, link
        self.scope = dict(org=org, project=project, host=host)
        self.current = current
        self.replies = replies is True
        self.handlers = dict(handlers or {})
        if not set(self.handlers) <= {"start", "update", "stop"} or not all(
            callable(h) for h in self.handlers.values()
        ):
            raise ValueError("Select supported local actions.")
        self.pending = None

    def poll(self):
        """Consume one message and return a bounded provider-safe receipt."""
        if self.pending and self.pending.request.deadline <= self.inbox._now():
            self.pending = None
        if self.pending:
            try:
                self.inbox.review(self.link, self.pending.request)
            except PermissionError:
                self.pending = None
                raise
            return dict(state="awaiting_local_review")
        request = self.inbox.take(self.link, **self.scope)
        if request is None:
            return None
        current = self.current()
        if request.action in {"result", "status"}:
            if self.replies:
                from kaos.harness.message_replies import enqueue

                return enqueue(self.inbox, self.link, request, current)
            return summary(current or {})
        if request.action not in self.handlers:
            return dict(state="disabled")
        self.inbox.review(self.link, request, begin=True)
        self.pending = Review(request, secrets.token_urlsafe(24), self._generation(current))
        return dict(state="awaiting_local_review", deadline=request.deadline)

    @staticmethod
    def _generation(run):
        # Pin the exact conversation and run. A newer build must not inherit
        # an authorization intended for the previous task.
        run = run or {}
        return repr((run.get("id"), run.get("generation"), run.get("state")))

    def decide(self, ticket, *, approved):
        """Only local UI receives a ticket. Call the selected workflow at most once."""
        review = self.pending
        if (
            not review
            or type(ticket) is not str
            or not secrets.compare_digest(ticket, review.ticket)
        ):
            raise PermissionError("Review the current request on this host.")
        if type(approved) is not bool:
            raise ValueError("Confirm this request on the host.")
        changed = self._generation(self.current()) != review.generation
        self.pending = None
        self.inbox.confirm(self.link, review.request, approved=approved and not changed)
        if changed:
            raise PermissionError("The current task changed.")
        if not approved:
            return dict(state="denied")
        self.handlers[review.request.action](review.request)
        return dict(state="submitted")

    def unlink(self):
        self.pending = None
        self.inbox.unlink(self.link)
