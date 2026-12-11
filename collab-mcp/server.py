"""Remote MCP server for collab2 — thin adapter over the admin REST API."""

from __future__ import annotations

import json
import os
import signal
import sys
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.auth import StaticTokenVerifier
from starlette.requests import Request
from starlette.responses import JSONResponse

from admin_client import AdminApiError, AdminClient, resolve_access_key

ADMIN = AdminClient()


def _require_auth_token() -> str:
    token = os.getenv("MCP_AUTH_TOKEN")
    if not token:
        print("MCP_AUTH_TOKEN is required", file=sys.stderr)
        sys.exit(1)
    return token


def _err(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, AdminApiError):
        return {"error": True, "status": exc.status_code, "detail": exc.body}
    return {"error": True, "detail": str(exc)}


def _ok(data: Any) -> str:
    """Serialize tool results as JSON text for broad MCP client compatibility."""
    return json.dumps(data, ensure_ascii=False, default=str)


auth = StaticTokenVerifier(
    tokens={_require_auth_token(): {"sub": "collab2-mcp", "client_id": "mcp"}}
)

mcp = FastMCP(
    name="collab2",
    instructions=(
        "collab2 is a Collaborator-like out-of-band interaction server "
        "(HTTP, DNS, SMTP). Use these tools to create domains, poll captured "
        "interactions, and configure HTTP response patterns and DNS records.\n"
        "Most tools require an accessKey (domain share key) unless "
        "DEFAULT_ACCESS_KEY is set on the server.\n"
        "Domain model: create_domain allocates one label under BASE_DOMAIN "
        "(e.g. foo.example.com). Deeper names like bar.foo.example.com are "
        "handled by the same domain; do not put dots in the host label. "
        "For DNS, set the record name to a relative label (e.g. bar or "
        "baz.bar) to answer queries for lower-level names."
    ),
    auth=auth,
)


@mcp.custom_route("/health", methods=["GET"])
async def health(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


# ---- Domain ----


@mcp.tool()
async def create_domain(host: str | None = None) -> str:
    """Create a new collab2 collaboration domain and return {accessKey, host}.

    host is a single DNS label under BASE_DOMAIN (not a FQDN). If omitted, a
    random label is generated. The full hostname becomes `<host>.<BASE_DOMAIN>`.

    Constraints for host:
    - Allowed characters: letters, digits, underscore, hyphen (a-zA-Z0-9_-)
    - Must NOT start with underscore (_)
    - Must NOT contain a dot (.) — only one label; nested names are not created
      as separate domains
    - Reserved value "www" is rejected

    Scope: any deeper subdomain under this host is also handled by the same
    domain (e.g. after creating foo.example.com, requests to bar.foo.example.com
    are captured too). For custom DNS answers at those lower levels, create DNS
    records and set name to the relative label (e.g. "bar" or "baz.bar").
    """
    try:
        payload: dict[str, Any] = {}
        if host:
            payload["host"] = host
        return _ok(await ADMIN.post("/createDomain", payload))
    except Exception as exc:
        return _ok(_err(exc))


@mcp.tool()
async def get_domain(access_key: str | None = None) -> str:
    """Return the domain hostname and interaction counts for an accessKey.

    Response fields: host, requestCountHttp, requestCountDns, requestCountSmtp.
    Use this to verify an accessKey and see whether new traffic arrived.
    """
    try:
        return _ok(
            await ADMIN.post(
                "/getDomain", {"accessKey": resolve_access_key(access_key)}
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


# ---- Interactions ----


def _interaction_payload(
    access_key: str | None,
    after: int | None = None,
    before: int | None = None,
    limit: int | None = None,
    offset: int | None = None,
    search: str | None = None,
    sort: str | None = None,
    pattern_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "accessKey": resolve_access_key(access_key),
        "includeBody": True,
    }
    if after is not None:
        payload["after"] = after
    if before is not None:
        payload["before"] = before
    if limit is not None:
        payload["limit"] = limit
    if offset is not None:
        payload["offset"] = offset
    if search is not None:
        payload["search"] = search
    if sort is not None:
        payload["sort"] = sort
    if pattern_id is not None:
        payload["patternId"] = pattern_id
    return payload


@mcp.tool()
async def get_http_requests(
    access_key: str | None = None,
    after: int | None = None,
    before: int | None = None,
    limit: int | None = 50,
    offset: int | None = None,
    search: str | None = None,
    sort: str | None = "desc",
    pattern_id: str | None = None,
) -> str:
    """List captured HTTP interactions for the domain (including deeper subdomains).

    Timestamps are unix seconds. Optional filters:
    - after / before: exclusive time bounds (do not combine both)
    - search: matches path and method
    - pattern_id: only requests that hit a specific HTTP pattern
    - limit / offset / sort (asc|desc): pagination; defaults to newest first
    Returns {requests, hasMore}. rawrequest is base64-encoded.
    """
    try:
        return _ok(
            await ADMIN.post(
                "/getRequests",
                _interaction_payload(
                    access_key, after, before, limit, offset, search, sort, pattern_id
                ),
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


@mcp.tool()
async def get_dns_requests(
    access_key: str | None = None,
    after: int | None = None,
    before: int | None = None,
    limit: int | None = 50,
    offset: int | None = None,
    search: str | None = None,
    sort: str | None = "desc",
) -> str:
    """List captured DNS queries for the domain (including deeper subdomains).

    Optional filters: after/before (unix seconds), search (qname/qtype),
    limit/offset/sort. Returns {requests, hasMore}.
    """
    try:
        return _ok(
            await ADMIN.post(
                "/getDNSRequests",
                _interaction_payload(
                    access_key, after, before, limit, offset, search, sort
                ),
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


@mcp.tool()
async def get_smtp_requests(
    access_key: str | None = None,
    after: int | None = None,
    before: int | None = None,
    limit: int | None = 50,
    offset: int | None = None,
    search: str | None = None,
    sort: str | None = "desc",
) -> str:
    """List captured SMTP messages for the domain (mail to *@*.<domain>).

    Optional filters: after/before (unix seconds), search (from/to),
    limit/offset/sort. Returns {requests, hasMore}. data is base64-encoded.
    """
    try:
        return _ok(
            await ADMIN.post(
                "/getSMTPRequests",
                _interaction_payload(
                    access_key, after, before, limit, offset, search, sort
                ),
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


# ---- HTTP patterns ----


@mcp.tool()
async def get_patterns(access_key: str | None = None) -> str:
    """List HTTP response patterns configured for the domain.

    Each pattern matches request paths (regex) and defines the HTTP response
    (status, headers, body) or an optional externalHandler URL to proxy to.
    """
    try:
        return _ok(
            await ADMIN.post(
                "/getPatterns", {"accessKey": resolve_access_key(access_key)}
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


@mcp.tool()
async def create_pattern(access_key: str | None = None) -> str:
    """Create a new HTTP pattern with defaults (match .*, priority 0, 200, empty body).

    Returns the created pattern including its id. Call update_pattern next to
    set the path regex, status, headers, body, or externalHandler.
    """
    try:
        return _ok(
            await ADMIN.post(
                "/createPattern", {"accessKey": resolve_access_key(access_key)}
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


@mcp.tool()
async def update_pattern(
    pattern_id: str,
    access_key: str | None = None,
    pattern: str | None = None,
    priority: int | None = None,
    response_body: str | None = None,
    response_code: int | None = None,
    response_headers: list[dict[str, str]] | None = None,
    external_handler: str | None = None,
) -> str:
    """Update an HTTP pattern by id. Only provided fields change; others are preserved.

    Fields:
    - pattern: regex matched against the request path
    - priority: higher wins when multiple patterns match
    - response_code / response_body / response_headers: static response
      (headers is a list of {key, value} objects)
    - external_handler: optional URL; when set, the agent reverse-proxies there
    """
    try:
        key = resolve_access_key(access_key)
        patterns = await ADMIN.post("/getPatterns", {"accessKey": key})
        current = next((p for p in patterns if p.get("id") == pattern_id), None)
        if not current:
            return _ok({"error": True, "detail": f"pattern not found: {pattern_id}"})

        response: dict[str, Any] = {
            "id": pattern_id,
            "pattern": current.get("pattern"),
            "priority": current.get("priority"),
            "responsebody": current.get("responsebody"),
            "responsecode": current.get("responsecode"),
            "responseheaders": current.get("responseheaders"),
        }
        if "externalHandler" in current:
            response["externalHandler"] = current["externalHandler"]

        if pattern is not None:
            response["pattern"] = pattern
        if priority is not None:
            response["priority"] = priority
        if response_body is not None:
            response["responsebody"] = response_body
        if response_code is not None:
            response["responsecode"] = response_code
        if response_headers is not None:
            response["responseheaders"] = response_headers
        if external_handler is not None:
            response["externalHandler"] = external_handler

        return _ok(
            await ADMIN.post(
                "/updatePattern",
                {"accessKey": key, "response": response},
            )
        )
    except Exception as exc:
        return _ok(_err(exc))

@mcp.tool()
async def delete_pattern(pattern_id: str, access_key: str | None = None) -> str:
    """Delete an HTTP response pattern by id. Returns {success: bool}."""
    try:
        return _ok(
            await ADMIN.post(
                "/deletePattern",
                {
                    "accessKey": resolve_access_key(access_key),
                    "id": pattern_id,
                },
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


# ---- DNS records ----


@mcp.tool()
async def get_dns_records(access_key: str | None = None) -> str:
    """List configured DNS records for the domain.

    Record name is relative to the collaboration host: "@" is the apex
    (foo.example.com); "bar" answers bar.foo.example.com; "baz.bar" answers
    deeper names. Use this for custom answers at lower-level subdomains.
    """
    try:
        return _ok(
            await ADMIN.post(
                "/getDnsRecords", {"accessKey": resolve_access_key(access_key)}
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


@mcp.tool()
async def create_dns_record(access_key: str | None = None) -> str:
    """Create a new DNS record with defaults (TXT, name "@", empty value, ttl 3600).

    Returns the created record including its id. Call update_dns_record to set
    type, name (relative label for lower-level subdomains), value, or rebind mode.
    """
    try:
        return _ok(
            await ADMIN.post(
                "/createDnsRecord", {"accessKey": resolve_access_key(access_key)}
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


@mcp.tool()
async def update_dns_record(
    record_id: str,
    access_key: str | None = None,
    name: str | None = None,
    record_type: str | None = None,
    response_type: str | None = None,
    value: str | None = None,
    value1: str | None = None,
    value2: str | None = None,
    ttl: str | None = None,
) -> str:
    """Update a DNS record by id. Only provided fields change; others are preserved.

    - name: relative to the domain apex. "@" = the collaboration host itself;
      "bar" = bar.<host>; "a.b" = a.b.<host> (custom records for lower levels)
    - record_type: A, AAAA, TXT, CNAME, MX, etc.
    - response_type: "static" (uses value + ttl) or "rebind" (alternates value1/value2)
    - value / value1 / value2 / ttl: payload depending on response_type
    """
    try:
        key = resolve_access_key(access_key)
        records = await ADMIN.post("/getDnsRecords", {"accessKey": key})
        current = next((r for r in records if r.get("id") == record_id), None)
        if not current:
            return _ok({"error": True, "detail": f"dns record not found: {record_id}"})

        record: dict[str, Any] = dict(current)
        record["id"] = record_id
        if response_type is not None:
            record["responsetype"] = response_type
        elif "responsetype" not in record:
            record["responsetype"] = "static"
        if name is not None:
            record["name"] = name
        if record_type is not None:
            record["type"] = record_type
        if value is not None:
            record["value"] = value
        if value1 is not None:
            record["value1"] = value1
        if value2 is not None:
            record["value2"] = value2
        if ttl is not None:
            record["ttl"] = ttl

        return _ok(
            await ADMIN.post(
                "/updateDnsRecord",
                {"accessKey": key, "record": record},
            )
        )
    except Exception as exc:
        return _ok(_err(exc))

@mcp.tool()
async def delete_dns_record(record_id: str, access_key: str | None = None) -> str:
    """Delete a DNS record by id. Returns {success: bool}."""
    try:
        return _ok(
            await ADMIN.post(
                "/deleteDnsRecord",
                {
                    "accessKey": resolve_access_key(access_key),
                    "id": record_id,
                },
            )
        )
    except Exception as exc:
        return _ok(_err(exc))


def _reload_on_sighup(signum: int, frame: Any) -> None:
    """Re-exec the process so uvicorn picks up renewed TLS certificates."""
    print("Received SIGHUP, reloading process to apply new TLS certificates...", flush=True)
    os.execv(sys.executable, [sys.executable, *sys.argv])


if __name__ == "__main__":
    host = os.getenv("MCP_HOST", "0.0.0.0")
    port = int(os.getenv("MCP_PORT", "8080"))
    path = os.getenv("MCP_PATH", "/mcp")
    cert_file = os.getenv("MCP_SSL_CERTFILE", "/opt/collab/certs/fullchain.pem")
    key_file = os.getenv("MCP_SSL_KEYFILE", "/opt/collab/certs/privkey.pem")
    if not os.path.isfile(cert_file) or not os.path.isfile(key_file):
        print(
            f"TLS cert/key required: {cert_file}, {key_file}",
            file=sys.stderr,
        )
        sys.exit(1)

    signal.signal(signal.SIGHUP, _reload_on_sighup)

    mcp.run(
        transport="http",
        host=host,
        port=port,
        path=path,
        show_banner=False,
        uvicorn_config={
            "ssl_certfile": cert_file,
            "ssl_keyfile": key_file,
        },
    )
