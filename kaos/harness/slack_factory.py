"""Boundary between the authenticated Slack inbox and a trusted Factory host."""

import asyncio
from pathlib import Path
import re

from kaos import Kaos
from kaos.harness import agent_pool, checks, connectors, shared
from kaos.harness.factory import Factory
from kaos.harness.runner_factory import _limits, prepare
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import Workspace


class Engine:
    def __init__(self, home, config, model, router):
        self.home, self.config = Path(home), config
        self.model, self.router = model, router

    def path(self, scope):
        if not re.fullmatch(r"personal:[UW][A-Z0-9]{2,31}|project:[a-z][a-z0-9_-]{0,39}", scope):
            raise ValueError("Unknown Factory scope.")
        return self.home / (scope.replace(":", "-") + ".db")

    async def ask(self, agent, history):
        result = await self.router.route(
            agent, history, [], {"force_model": self.model, "max_tokens": 640}
        )
        return result.content or "No text returned."

    async def read(self, resource):
        connector = connectors.find(resource["connector"])
        if connector.scope != "user" or not connector.enabled or not connector.approved:
            raise PermissionError
        hub = connectors.ConnectorHub([connector])
        try:
            async with asyncio.timeout(45):
                await hub.connect()
                return await hub.read_resource(connector.name, resource["uri"])
        finally:
            await hub.close()

    def _plan(self, spec, brief):
        return dict(
            cwd=spec["root"],
            goal=brief,
            verify=spec["verify"],
            acceptance=spec["acceptance"],
            assignments=agent_pool.compile_team([dict(model=self.model, task=brief, after=[])]),
        )

    @staticmethod
    def _sync(scope, spec, bank, key):
        if scope.startswith("project:") and spec.get("sync"):
            info = shared.sync(
                bank, key, shared.home(Path(spec["root"])), check_mode="auto", checks_only=True
            )
            if info.get("review_incomplete"):
                raise ValueError("Review the team repository first.")

    def _inspect(self, scope, spec, brief):
        root = Path(spec["root"])
        if root.resolve(strict=True) != root:
            raise PermissionError
        with Kaos(str(self.path(scope))) as db:
            service = Factory(db, None, self.config, import_shared=False)
            if brief is not None:
                return prepare(
                    service,
                    self._plan(spec, brief),
                    "review",
                    spec.get("limit", 4),
                    sync_checks=lambda bank, key: self._sync(scope, spec, bank, key),
                )
            with Workspace(root, network=False) as ws:
                self._sync(scope, spec, service.bank, ws.scope)
                titles = [rule.title for rule, _ in checks.entries(service.bank, ws.scope)]
                return f"{len(titles)} active checks" + "".join(
                    "\n• " + t[:140] for t in titles[:10]
                )

    async def checks(self, scope, spec):
        return await asyncio.to_thread(self._inspect, scope, spec, None)

    async def prepare(self, scope, spec, brief):
        return await asyncio.to_thread(self._inspect, scope, spec, brief)

    async def run(self, scope, spec, brief, pins, started=None):
        if await self.prepare(scope, spec, brief) != pins:
            raise PermissionError
        with Kaos(str(self.path(scope))) as db:

            def backend(model):
                if model != self.model:
                    raise PermissionError
                return NativeBackend(self.router, model=model)

            service = Factory(db, backend, self.config, import_shared=False)
            run = service.start(
                **self._plan(spec, brief),
                mode="review",
                ceiling=_limits(self.config, spec.get("limit", 4))[0],
                approved_tree=pins["base"],
            )
            try:
                if started:
                    started(run["id"])
                result = await service.wait(run["id"])
            except (asyncio.CancelledError, Exception):
                await service.stop(run["id"])
                await service.wait(run["id"])
                raise
            return result["state"], result["id"]
