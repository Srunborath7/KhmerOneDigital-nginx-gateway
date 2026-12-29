"""Routing contract of the KhmerOneDigital nginx gateway.

Runs inside docker-compose.test.yml against stand-in upstreams. Standard
library only, so the runner needs no pip install.
"""
import json
import os
import time
import unittest
import urllib.error
import urllib.request

BASE = os.environ.get("GATEWAY_URL", "http://gateway").rstrip("/")


def call(path, method="GET", headers=None, body=None):
    req = urllib.request.Request(BASE + path, method=method, data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def call_json(*args, **kwargs):
    status, headers, raw = call(*args, **kwargs)
    return status, headers, (json.loads(raw) if raw else None)


def wait_for_stubs():
    """Stubs start in parallel with the gateway; give them a moment."""
    deadline = time.time() + 30
    while time.time() < deadline:
        status, _, body = call_json("/api/v1/auth/ping")
        if status == 200 and body and body.get("service") == "khmeronedigital-auth-service":
            return
        time.sleep(0.5)
    raise RuntimeError("stub upstreams never came up")


class Routing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wait_for_stubs()

    ROUTES = {
        # Auth service
        "/api/v1/auth/login": "khmeronedigital-auth-service",
        "/api/v1/roles": "khmeronedigital-auth-service",
        "/api/v1/permissions": "khmeronedigital-auth-service",
        # Core service
        "/api/v1/companies": "khmeronedigital-core-service",
        "/api/v1/branches": "khmeronedigital-core-service",
        "/api/v1/departments": "khmeronedigital-core-service",
        "/api/v1/positions": "khmeronedigital-core-service",
        "/api/v1/employees?page=1": "khmeronedigital-core-service",
        "/api/v1/resigns": "khmeronedigital-core-service",
        "/api/v1/settings": "khmeronedigital-core-service",
        "/api/v1/supplier-types": "khmeronedigital-core-service",
        "/api/v1/suppliers": "khmeronedigital-core-service",
        "/api/v1/warehouses": "khmeronedigital-core-service",
        # Attendance service
        "/api/v1/work-schedules": "khmeronedigital-attendance-service",
        "/api/v1/employee-work-schedules": "khmeronedigital-attendance-service",
        "/api/v1/attendances": "khmeronedigital-attendance-service",
        "/api/v1/holiday-calendars": "khmeronedigital-attendance-service",
        "/api/v1/events": "khmeronedigital-attendance-service",
        "/api/v1/event-types": "khmeronedigital-attendance-service",
        "/api/v1/leave-requests": "khmeronedigital-attendance-service",
        "/api/v1/leave-types": "khmeronedigital-attendance-service",
        "/api/v1/check-in-locations": "khmeronedigital-attendance-service",
        "/api/v1/attendance-settings": "khmeronedigital-attendance-service",
        "/api/v1/overtime-requests": "khmeronedigital-attendance-service",
        # Inventory service
        "/api/v1/categories": "khmeronedigital-inventory-service",
        "/api/v1/brands": "khmeronedigital-inventory-service",
        "/api/v1/units": "khmeronedigital-inventory-service",
        "/api/v1/products": "khmeronedigital-inventory-service",
        "/api/v1/product-variants": "khmeronedigital-inventory-service",
        "/api/v1/product-details": "khmeronedigital-inventory-service",
        "/api/v1/stocks": "khmeronedigital-inventory-service",
        "/api/v1/inventory-settings": "khmeronedigital-inventory-service",
        "/uploads/products/test.png": "khmeronedigital-inventory-service",
    }

    def test_each_prefix_reaches_its_service_with_path_unchanged(self):
        for path, service in self.ROUTES.items():
            with self.subTest(path=path):
                status, _, body = call_json(path)
                self.assertEqual(status, 200, body)
                self.assertEqual(body["service"], service)
                self.assertEqual(body["path"], path, "path must be forwarded untouched")

    def test_all_methods_and_body_are_forwarded(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                status, _, body = call_json(
                    "/api/v1/branches", method=method,
                    headers={"Content-Type": "application/json"}, body=b'{"name":"HQ"}',
                )
                self.assertEqual(status, 200, body)
                self.assertEqual(body["method"], method)
                self.assertEqual(body["body_bytes"], len(b'{"name":"HQ"}'))

    def test_large_upload_is_allowed(self):
        payload = b"x" * (20 * 1024 * 1024)
        status, _, body = call_json(
            "/api/v1/products/upload", method="POST",
            headers={"Content-Type": "application/octet-stream"}, body=payload,
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["body_bytes"], len(payload))

    def test_over_limit_upload_is_refused(self):
        status, _, _ = call(
            "/api/v1/products/upload", method="POST",
            headers={"Content-Type": "application/octet-stream"}, body=b"x" * (56 * 1024 * 1024),
        )
        self.assertEqual(status, 413)


class Headers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wait_for_stubs()

    def test_proxy_headers_are_set(self):
        _, _, body = call_json("/api/v1/products", headers={"Host": "api.example.com"})
        h = body["headers"]
        self.assertEqual(h["host"], "api.example.com")
        self.assertTrue(h.get("x-real-ip"))
        self.assertEqual(h["x-forwarded-proto"], "http")
        self.assertEqual(h["x-forwarded-for"], h["x-real-ip"])

    def test_x_forwarded_for_appends_the_real_peer_last(self):
        _, _, body = call_json("/api/v1/auth/login", headers={"X-Forwarded-For": "6.6.6.6"})
        hops = [x.strip() for x in body["headers"]["x-forwarded-for"].split(",")]
        self.assertEqual(hops[0], "6.6.6.6")
        self.assertEqual(hops[-1], body["headers"]["x-real-ip"])
        self.assertEqual(len(hops), 2)

    def test_request_id_is_kept_or_generated(self):
        _, _, body = call_json("/api/v1/products", headers={"X-Request-ID": "trace-123"})
        self.assertEqual(body["headers"]["x-request-id"], "trace-123")
        _, _, body = call_json("/api/v1/products")
        self.assertRegex(body["headers"]["x-request-id"], r"^[0-9a-f]{32}$")

    def test_authorization_and_language_reach_the_service(self):
        _, _, body = call_json(
            "/api/v1/employees", headers={"Authorization": "Bearer ok", "X-Language": "2"}
        )
        self.assertEqual(body["headers"]["authorization"], "Bearer ok")
        self.assertEqual(body["headers"]["x-language"], "2")

    def test_server_version_is_hidden(self):
        _, headers, _ = call("/gateway-health")
        self.assertEqual(headers.get("Server"), "nginx")

    def test_service_own_401_passes_through_untouched(self):
        status, _, body = call_json("/api/v1/branches/force-401")
        self.assertEqual(status, 401)
        self.assertEqual(body["msg"], "from service")


class BehindHostNginx(unittest.TestCase):
    """Servers: VM host nginx (TLS) -> gateway -> service. `front` runs the real
    host-nginx/khmeronedigital-api.conf; the gateway trusts only that container."""
    FRONT = os.environ.get("FRONT_URL", "http://front").rstrip("/")

    @classmethod
    def setUpClass(cls):
        wait_for_stubs()
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                urllib.request.urlopen(cls.FRONT + "/gateway-health", timeout=3)
                return
            except Exception:
                time.sleep(0.5)
        raise RuntimeError("front proxy never came up")

    def via_front(self, path, **kw):
        global BASE
        saved, BASE = BASE, self.FRONT
        try:
            return call_json(path, **kw)
        finally:
            BASE = saved

    def test_routes_work_through_host_nginx(self):
        status, _, body = self.via_front("/api/v1/branches")
        self.assertEqual(status, 200)
        self.assertEqual(body["service"], "khmeronedigital-core-service")
        self.assertEqual(body["path"], "/api/v1/branches")

    def test_service_sees_the_real_client_not_host_nginx(self):
        _, _, body = self.via_front("/api/v1/auth/login", headers={"X-Forwarded-For": "6.6.6.6"})
        h = body["headers"]
        client = h["x-real-ip"]
        self.assertNotEqual(client, "10.213.78.250", "service sees host nginx, not the client")
        self.assertNotEqual(client, "6.6.6.6", "forged X-Forwarded-For was trusted")
        self.assertTrue(client.startswith("10.213.78."), client)
        self.assertEqual(h["x-forwarded-for"].split(",")[-1].strip(), client)

    def test_https_from_host_nginx_reaches_the_service(self):
        _, _, body = self.via_front("/api/v1/products")
        self.assertEqual(body["headers"]["x-forwarded-proto"], "https")

    def test_client_request_id_survives_both_proxies(self):
        _, _, body = self.via_front("/api/v1/products", headers={"X-Request-ID": "edge-42"})
        self.assertEqual(body["headers"]["x-request-id"], "edge-42")

    def test_internal_block_still_applies(self):
        status, _, _ = self.via_front("/api/v1/internal/by-code/TA/data")
        self.assertEqual(status, 404)

    def test_large_upload_passes_both_proxies(self):
        payload = b"x" * (20 * 1024 * 1024)
        status, _, body = self.via_front(
            "/api/v1/products/upload", method="POST",
            headers={"Content-Type": "application/octet-stream"}, body=payload,
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["body_bytes"], len(payload))


class InternalRoutesAreNotPublished(unittest.TestCase):
    PATHS = [
        "/api/v1/internal/data",
        "/api/v1/auth/internal/sessions",
        "/api/v1/employees/internal/sync",
        "/api/v1/attendances/internal/recalc",
        "/api/v1/products/internal/stock",
    ]

    def test_internal_paths_return_404_without_reaching_a_service(self):
        for path in self.PATHS:
            for method in ("GET", "POST", "DELETE"):
                with self.subTest(path=path, method=method):
                    status, headers, body = call_json(path, method=method)
                    self.assertEqual(status, 404)
                    self.assertEqual(body["code"], 404)
                    self.assertNotIn("service", body)
                    self.assertIn("application/json", headers.get("Content-Type", ""))


class GatewayOwnRoutes(unittest.TestCase):
    def test_health(self):
        status, _, body = call_json("/gateway-health")
        self.assertEqual((status, body), (200, {"status": "ok"}))

    def test_unknown_api_path_is_json_404(self):
        for path in ("/api/v1/unknown", "/api/v2/anything"):
            with self.subTest(path=path):
                status, _, body = call_json(path)
                self.assertEqual(status, 404)
                self.assertEqual(body["code"], 404)

    def test_down_service_is_json_503_and_others_keep_working(self):
        status, _, body = call_json("/")
        self.assertEqual(status, 503)
        self.assertEqual(body["code"], 503)
        status, _, _ = call_json("/api/v1/products")
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
