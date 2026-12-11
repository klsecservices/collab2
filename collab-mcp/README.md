# collab2 MCP server

Remote MCP (Streamable HTTP) adapter over the collab2 admin API. Runs as a separate Docker service and talks to `admin` on the internal network — it does **not** use nginx basic auth.

## Environment

| Variable | Required | Description |
|----------|----------|-------------|
| `MCP_AUTH_TOKEN` | yes | Bearer token clients must send |
| `ADMIN_URL` | no | Admin base URL (default `http://admin`) |
| `DEFAULT_ACCESS_KEY` | no | Default domain access key if tools omit `access_key` |
| `MCP_HOST` | no | Bind host (default `0.0.0.0`) |
| `MCP_PORT` | no | Bind port (default `8080`) |
| `MCP_PATH` | no | MCP endpoint path (default `/mcp`) |
| `MCP_SSL_CERTFILE` | no | TLS cert path (default `/opt/collab/certs/fullchain.pem`) |
| `MCP_SSL_KEYFILE` | no | TLS key path (default `/opt/collab/certs/privkey.pem`) |

Add `MCP_AUTH_TOKEN` (and optionally `DEFAULT_ACCESS_KEY`) to your `.env` / `.env.dev` / `.env.prod`.

TLS uses certs from `collab-data/certs` (same as nginx/agent), mounted via docker-compose. On `SIGHUP` the process re-execs to load renewed certificates (sent by certbot `deploy-hook.sh`).

## Tools

- **Domain:** `create_domain`, `get_domain`
- **Interactions:** `get_http_requests`, `get_dns_requests`, `get_smtp_requests`
- **HTTP patterns:** `get_patterns`, `create_pattern`, `update_pattern`, `delete_pattern`
- **DNS records:** `get_dns_records`, `create_dns_record`, `update_dns_record`, `delete_dns_record`

Health check (unauthenticated): `GET /health`.

## Connect from Cursor

1. Expose the MCP port (compose maps `8080:8080` by default). The service speaks HTTPS directly.
2. In Cursor MCP settings, add a remote server:

```json
{
  "mcpServers": {
    "collab2": {
      "url": "https://YOUR_HOST:8080/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_MCP_AUTH_TOKEN"
      }
    }
  }
}
```

Replace `YOUR_HOST` (must match the certificate SAN, e.g. your `BASE_DOMAIN`) and `YOUR_MCP_AUTH_TOKEN`.

Pass `access_key` in tool calls, or set `DEFAULT_ACCESS_KEY` on the server for a single shared domain.

## Connect from OpenCode

Use a static Bearer token and **disable OAuth** — otherwise OpenCode treats `WWW-Authenticate: Bearer` as an OAuth challenge and can hang until the ~30s startup timeout.

```jsonc
{
  "mcp": {
    "collab2": {
      "type": "remote",
      "url": "https://YOUR_HOST:8080/mcp",
      "oauth": false,
      "headers": {
        "Authorization": "Bearer YOUR_MCP_AUTH_TOKEN"
      },
      "enabled": true,
      "timeout": 60000
    }
  }
}
```

Check status with `opencode mcp list` / `opencode mcp debug collab2`.
