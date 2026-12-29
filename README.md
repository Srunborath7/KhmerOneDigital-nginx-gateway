# KhmerOneDigital-nginx-gateway

nginx reverse proxy in front of every KhmerOneDigital service and the web backend portal.

```
browser / portal ──► khmeronedigital-nginx-gateway :80 ──► khmeronedigital-auth-service:8000        /api/v1/auth, /api/v1/roles, /api/v1/permissions
                                                       ──► khmeronedigital-core-service:8000        /api/v1/companies, /branches, /departments, /positions, /employees, /resigns, /settings, /supplier-types, /suppliers, /warehouses
                                                       ──► khmeronedigital-attendance-service:8000  /api/v1/work-schedules, /employee-work-schedules, /attendances, /holiday-calendars, /events, /event-types, /leave-requests, /leave-types, /check-in-locations, /attendance-settings, /overtime-requests
                                                       ──► khmeronedigital-inventory-service:8000   /api/v1/categories, /brands, /units, /products, /product-variants, /product-details, /stocks, /inventory-settings, /uploads
                                                       ──► khmeronedigital-web-backend-portal:3000  /
```

Everything runs on the shared Docker network **`khmeronedigital-net`**.

## Layout

| Path | What it is |
| --- | --- |
| `templates/default.conf.template` | **All routes.** One `location` per service prefix, blocked `/internal` paths, and `/` portal fallback. `${SERVER_NAME}` and `${TRUSTED_PROXY_CIDR}` are filled in at start. |
| `snippets/proxy_headers.conf` | The proxy headers every service location includes (`Host`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto`, `X-Request-ID`, HTTP/1.1). |
| `docker-compose.yml` | The gateway container (`khmeronedigital-nginx-gateway`), published on `${GATEWAY_PUBLISH:-80}`. |
| `host-nginx/khmeronedigital-api.conf` | **Servers only:** the VM's host nginx site (domain + HTTPS), forwarding everything to the gateway on `127.0.0.1:8080`. |
| `.env.example` | `GATEWAY_PUBLISH`, `TRUSTED_PROXY_CIDR`, `SERVER_NAME`, with local and server values. |
| `tests/` + `scripts/test-gateway.sh` | `nginx -t` + routing contract tests against stand-in services, including the host nginx → gateway chain. |

## Run locally

```bash
docker network create khmeronedigital-net   # once per machine
cd KhmerOneDigital-nginx-gateway
cp .env.example .env                        # optional; defaults are fine locally
docker compose up -d
curl -s localhost/gateway-health            # {"status":"ok"}
```

## Test

```bash
./scripts/test-gateway.sh
```

Runs `nginx -t` on the rendered config, then routing contract tests against stand-in upstreams on a private network (including `host-nginx/khmeronedigital-api.conf` in front of the gateway). Touches nothing outside its own throwaway stack.
