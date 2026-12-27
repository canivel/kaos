"""Desktop-managed, user-approved Factory hosts and short-lived viewers."""

import asyncio
import contextlib
from pathlib import Path
import shutil
import socket
from kaos.harness import machines, verification_plan


class Workspace:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.services = {}

    async def stop(self, key):
        job = self.services.pop(key, None)
        if job:
            job[1].cancel()
            await asyncio.gather(job[1], return_exceptions=True)

    async def close(self):
        async with self.lock:
            for key in list(self.services):
                await self.stop(key)

    async def start(self, key, context):
        async with self.lock:
            await self.stop(key)
            started = asyncio.get_running_loop().create_future()

            async def manage():
                try:
                    async with context as port:
                        started.set_result(port)
                        await asyncio.sleep(3600)
                except Exception as exc:
                    if not started.done():
                        started.set_exception(exc)

            task = asyncio.create_task(manage())
            try:
                port = await started
            except BaseException:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                raise
            url = f"http://127.0.0.1:{port}/"
            self.services[key] = (url, task)
            return {"url": url}

    def url(self, key):
        if key in self.services and not self.services[key][1].done():
            return self.services[key][0]


@contextlib.asynccontextmanager
async def tunnel(host, remote):
    from kaos.harness.companion_link import arguments

    ssh = shutil.which("ssh")
    if not ssh:
        raise ValueError("OpenSSH is unavailable on this computer.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = await asyncio.create_subprocess_exec(
        ssh,
        *arguments(host, remote, local=port),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(12):
            while proc.returncode is None:
                try:
                    _, writer = await asyncio.open_connection("127.0.0.1", port)
                except OSError:
                    await asyncio.sleep(0.1)
                    continue
                writer.close()
                await writer.wait_closed()
                break
            else:
                raise ValueError("Unable to connect. Check the trusted host and your SSH account.")
        yield port
    except TimeoutError as exc:
        raise ValueError("This computer did not answer.") from exc
    finally:
        if proc.returncode is None:
            proc.kill()
        await proc.wait()


def options(desk, folder):
    if not folder:
        raise ValueError("Choose a project first.")
    root = Path(folder).resolve(strict=True)
    plan = verification_plan.suggestion(desk.afs, root, desk.config)
    return {"cwd": str(root), "name": root.name, "identity": machines.identity(root), **plan}


async def handle(desk, data, mode):
    workspace = desk.workspace
    action = data["action"]
    if action == "stations":
        return dict(
            machines=machines.directory(), local=machines.enabled(), review=workspace.url("review")
        )
    if action == "station_options":
        return options(desk, data.get("cwd"))
    if data.get("approved") is not True:
        raise ValueError("Confirm this action first.")
    if action in ("review_end", "delivery_end"):
        async with workspace.lock:
            await workspace.stop("review" if action == "review_end" else "delivery")
        return {}
    if action in ("station_disable", "station_forget"):
        return machines.remove(data["name"], station=action == "station_disable")
    if mode not in ("ask", "auto"):
        raise ValueError("Select Ask or Auto in Settings to allow remote work.")
    if action == "station_enable":
        plan = options(desk, data["cwd"])
        choices = set(plan["choices"].values())
        if (
            plan["identity"] != data["identity"]
            or data["verify"] not in choices
            or data["acceptance"] not in choices
            or data["model"] not in {m["name"] for m in desk.models()}
        ):
            raise ValueError("Review the current project, model and checks again.")
        if any(x["name"] == data["name"] for x in machines.enabled()):
            raise ValueError("Choose a different name or disable the existing project first.")
        machines.alias(data["name"])
        if (
            type(data.get("calls")) is not int
            or not 1 <= data["calls"] <= 1000
            or data["verify"] == data["acceptance"]
        ):
            raise ValueError("Choose different tests and a call limit from 1 to 1,000.")
        machines.prepare_desktop()
        return machines.enable(
            data["name"],
            plan["cwd"],
            data["model"],
            data["verify"],
            data["acceptance"],
            data["calls"],
            new_only=True,
        )
    if action == "station_register":
        return await machines.register(data["name"], data["host"], data["project"])
    if action == "station" and data.get("change") in ("ping", "build"):
        goal = machines.brief(data.get("goal")) if data["change"] == "build" else None
        return await machines.contact(data["name"], goal)
    if action == "review_join":
        return await workspace.start("review", tunnel(data["host"], data["port"]))
    if action == "delivery_open":
        from kaos.harness.relay import loopback
        from kaos.harness.rollout import Delivery
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        delivery = Delivery(desk.factory)
        info = delivery.inspect(data["id"])
        target = info["target"]
        if not info["id"] or not target["stable"] or target["revision"] != data["revision"]:
            raise ValueError("Refresh the current rollout first.")
        app = TrustedHostMiddleware(delivery.app(target["scope"]), allowed_hosts=["127.0.0.1"])
        return await workspace.start("delivery", loopback(app))
    raise ValueError("Unknown workspace action.")
