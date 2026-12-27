"""Opt-in live release checks for Git-connected hosts. No provider credentials or redirects."""

from __future__ import annotations

import http.client
import ipaddress
import json
import math
import re
import socket
import ssl
import time
from urllib.parse import urlsplit

from kaos.harness.actions_delivery import DeliveryError, PrivateActions, require


def providers(files):
    hints = {
        "Vercel": {"vercel.json", "vercel.ts"},
        "Cloudflare": {"wrangler.toml", "wrangler.json", "wrangler.jsonc", ".dev.vars.example"},
        "AWS": {"amplify.yml", "amplify.yaml", "samconfig.toml", "cdk.json", "appspec.yml"},
    }
    return [label for label, names in hints.items() if names.intersection(files)]


def endpoint(url):
    require(
        isinstance(url, str)
        and len(url) < 300
        and re.fullmatch(r"https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9._/-]*)?", url),
        "Use a public HTTPS URL without credentials or parameters.",
    )
    host = urlsplit(url).hostname
    require(
        host
        and "." in host
        and ".." not in host
        and not host.endswith((".local", ".localhost", ".internal", "."))
        and host[-1].isalpha(),
        "Use a public DNS name for each environment.",
    )
    return url


def configuration(value):
    if value is None:
        return None
    require(
        isinstance(value, dict) and set(value) <= {"urls", "metric", "limit", "direction"},
        "Invalid live checks.",
    )
    urls = value.get("urls")
    require(
        isinstance(urls, dict) and set(urls) == set(PrivateActions.stages),
        "Provide all three health URLs.",
    )
    cleaned = {stage: endpoint(urls[stage]) for stage in PrivateActions.stages}
    require(len(set(cleaned.values())) == 3, "Each environment needs its own URL.")
    result = dict(urls=cleaned)
    if len(value) > 1:
        metric = value.get("metric")
        require(
            isinstance(metric, str)
            and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,47}", metric)
            and metric not in ("revision", "ok"),
            "Choose a numeric metric field.",
        )
        limit = value.get("limit")
        require(
            _numeric(limit) and value.get("direction") in ("min", "max"),
            "Set a minimum or maximum for this metric.",
        )
        result.update(metric=metric, limit=limit, direction=value["direction"])
    return result


def _numeric(number):
    return type(number) in (float, int) and -1e30 < number < 1e30 and math.isfinite(number)


def _unique(fields):
    result = dict(fields)
    require(len(result) == len(fields), "Duplicate health fields.")
    return result


def _public(ip):
    addr = ipaddress.ip_address(ip)
    if addr.version == 6 and (
        addr.ipv4_mapped
        or addr.sixtofour
        or addr.teredo
        or addr in ipaddress.ip_network("64:ff9b::/96")
    ):
        return False
    return addr.is_global and not (
        addr.is_multicast or addr.is_reserved or addr.is_loopback or addr.is_link_local
    )


def fetch(url):
    parts = urlsplit(endpoint(url))
    addresses = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
    require(
        addresses and all(_public(a[4][0]) for a in addresses),
        "Private network health checks are disabled.",
    )
    # Pin the approved address but check the certificate against the original name.
    family, kind, proto, _, address = addresses[0]
    context = ssl.create_default_context()
    with socket.socket(family, kind, proto) as raw:
        raw.settimeout(5)
        raw.connect(address)
        with context.wrap_socket(raw, server_hostname=parts.hostname) as tls:
            connection = http.client.HTTPSConnection(parts.hostname, timeout=5, context=context)
            connection.sock = tls
            try:
                connection.request(
                    "GET",
                    parts.path or "/",
                    headers={
                        "Accept": "application/json",
                        "Cache-Control": "no-cache",
                        "Connection": "close",
                    },
                )
                with connection.getresponse() as response:
                    require(
                        response.status == 200
                        and response.headers.get_content_type() == "application/json",
                        "Health response unavailable.",
                    )
                    data = response.read(8193)
                    require(len(data) <= 8192, "Health response too large.")
                    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
            finally:
                connection.close()


def observe(config, stage, revision, phase, save, allowed, *, read=fetch, sleep=time.sleep):
    """Wait for propagation, then require consecutive samples of the exact deployed Git commit."""
    config = configuration(config)
    url = config["urls"][stage]
    metric = config.get("metric")
    samples = 1 if phase == "baseline" else (3 if stage == "prod" else 2)
    matched = 0
    receipt = dict(phase=phase, revision=revision, passed=False, samples=0, required=samples)
    save(receipt.copy())
    for attempt in range(25):
        require(allowed(), "Release permission changed.")
        try:
            result = read(url)
        except (OSError, http.client.HTTPException, ValueError, RecursionError, DeliveryError):
            result = None
        if not isinstance(result, dict) or result.get("revision") != revision:
            if matched or phase == "baseline" or attempt >= 24:
                raise DeliveryError("Could not confirm the live revision.")
            sleep(5)
            continue
        require(result.get("ok") is True, "The live application reported a failure.")
        if metric:
            value = result.get(metric)
            require(_numeric(value), "Missing or invalid live metric.")
            receipt["value"] = value
            save(receipt.copy())
            require(
                value <= config["limit"]
                if config["direction"] == "max"
                else value >= config["limit"],
                "Live metric outside its approved range.",
            )
        matched += 1
        receipt.update(samples=matched, passed=matched == samples)
        save(receipt.copy())
        if matched == samples:
            return
        sleep(15 if stage == "prod" else 2)
    raise DeliveryError("Live observation incomplete.")
