import asyncio
import json
import socket
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from time import sleep

import pytest
from fastapi.testclient import TestClient

import forge.main as engine
from forge.hl7 import END, LIMIT, START, Message, ack
from forge.transform import transform
from test_engine import app, read_ack, sample, send


@pytest.mark.parametrize("kind", ["ADT^A01", "ADT^A04", "ADT^A08", "ORM^O01", "ORU^R01"])
def test_v25_compatibility(kind):
    message = Message(sample(kind).replace("|2.5.1", "|2.5"))
    message.validate()
    assert transform(message)["type"] == "collection"
    assert "|2.5\rMSA|AA|" in ack(message, "AA")


def test_scoped_identity_escaped_cx_and_ack(app):
    raw = sample().replace("DEMO&1.2.3.4.5&ISO", r"LOCAL\T\NAME").replace("Rao^Anaya", r"Rao^Ana\S\ya")
    with TestClient(app) as client:
        first = send(client, raw)
        second = send(client, raw.replace("DEMO-CONTROL", "SECOND"))
        third = send(client, raw.replace("LOCAL", "OTHER").replace("DEMO-CONTROL", "THIRD"))
        patient = first["bundle"]["entry"][0]["resource"]
        assert patient["name"][0]["given"] == ["Ana^ya"]
        assert patient["identifier"][0]["system"].endswith("LOCAL%26NAME")
        assert patient["id"] == second["bundle"]["entry"][0]["resource"]["id"]
        assert patient["id"] != third["bundle"]["entry"][0]["resource"]["id"]
        assert first["bundle"]["id"] != second["bundle"]["id"]
        malformed = sample().replace("DEMO-CONTROL", "CORRELATE") + "INVALID\r"
        for _ in range(2):
            rejected = send(client, malformed)
            assert "|T|2.5.1\rMSA|AR|CORRELATE\r" in rejected["ack"]


def test_obx_range_and_multiple_reports(app):
    with TestClient(app) as client:
        raw = sample()
        bad = send(client, raw.replace("13.4", "9" * 400))
        assert bad["status"] == "failed"
        assert "numeric range" in bad["error"]
        extra = "\r".join(row for row in raw.split("\r") if row.startswith(("OBR|", "OBX|")))
        result = send(client, raw.replace("DEMO-CONTROL", "GROUPED") + extra.replace("|NM|", "|ST|").replace("13.4", r"X\F\Y"))
        entries = result["bundle"]["entry"]
        observations = [entry for entry in entries if entry["resource"]["resourceType"] == "Observation"]
        reports = [entry["resource"] for entry in entries if entry["resource"]["resourceType"] == "DiagnosticReport"]
        assert observations[1]["resource"]["valueString"] == "X|Y"
        assert [report["result"][0]["reference"] for report in reports] == [obs["fullUrl"] for obs in observations]


def test_mllp_parallel_oversize_timeout_and_shutdown(app, monkeypatch):
    monkeypatch.setattr(engine, "MLLP_TIMEOUT", 0.8)
    with TestClient(app):
        address = ("127.0.0.1", app.state.mllp_port)

        def transmit(index):
            control = f"TCP-{index}"
            raw = sample("ADT^A01").replace("DEMO-CONTROL", control)
            with socket.create_connection(address, timeout=5) as client:
                client.sendall(START + raw.encode() + END)
                return f"MSA|AA|{control}" in read_ack(client)

        with ThreadPoolExecutor(max_workers=6) as pool:
            assert all(pool.map(transmit, range(6)))
        with socket.create_connection(address, timeout=5) as client:
            client.sendall(START + b"A" * (LIMIT + 1) + END)
            assert "MSA|AR|" in read_ack(client)
        with socket.create_connection(address, timeout=3) as client:
            client.sendall(START)
            assert client.recv(1) == b""
        open_connection = socket.create_connection(address, timeout=3)
    with open_connection:
        assert open_connection.recv(1) == b""
    with pytest.raises(OSError):
        socket.create_connection(address, timeout=1)


@pytest.fixture
def recipient():
    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            wire_payload = self.rfile.read(int(self.headers["Content-Length"]))
            payload = json.loads(wire_payload)
            self.server.payloads.append(wire_payload)
            self.server.calls.append((self.path, payload, self.headers["Idempotency-Key"]))
            if self.path == "/timeout":
                sleep(0.65)
            if self.path.startswith("/redirect"):
                self.send_response(302)
                self.send_header("Location", "/unexpected")
                self.end_headers()
                return
            if self.path.startswith("/status/"):
                self.send_response(int(self.path.rsplit("/", 1)[1]))
                self.end_headers()
                return
            body = {"resourceType": "Bundle", "type": "transaction-response", "entry": [
                {"response": {"status": "201 Created"}} for _ in payload["entry"]
            ]}
            if self.path == "/bad":
                body["entry"][0]["response"]["status"] = "400 Bad Request"
            encoded = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/fhir+json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            try:
                self.wfile.write(encoded)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as server:
        server.calls = []
        server.payloads = []
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.parametrize(("path","attempts","http_status"), [
    ("/status/400", 1, 400), ("/status/401", 1, 401), ("/status/403", 1, 403),
    ("/status/429", 2, 429), ("/status/500", 2, 500), ("/status/503", 2, 503),
    ("/redirect", 1, 302), ("/timeout", 2, None), ("/closed", 2, None),
    ("/transaction", 1, 200), ("/bad", 1, 200),
])
def test_wire_router(app, recipient, monkeypatch, path, attempts, http_status):
    monkeypatch.setenv("FORGE_EXTERNAL_DELIVERY", "1")
    approved = "https://approved.example" + path
    monkeypatch.setenv("FORGE_ALLOWED_URLS", approved)
    monkeypatch.setattr(engine, "OUTBOUND_TIMEOUT", 0.4)
    closed_port = recipient.server_port
    if path == "/closed":
        with socket.socket() as free_socket:
            free_socket.bind(("127.0.0.1", 0))
            closed_port = free_socket.getsockname()[1]

    async def controlled_address(target, local_demo):
        assert target == approved and not local_demo
        return f"http://127.0.0.1:{closed_port}{path}", {}, {}

    monkeypatch.setattr(engine, "delivery_address", controlled_address)
    mode = "transaction" if path in ("/transaction", "/bad") else "collection"
    with TestClient(app) as client:
        result = client.post("/api/destinations", json={"name": "Fixture", "url": approved, "mode": mode, "enabled": True})
        assert result.status_code == 201, result.text
        first = send(client, sample().replace("13.4", "13.400"))
        delivery = first["deliveries"][0]
        assert (delivery["status"], delivery["attempts"], delivery["http_status"]) == (
            "delivered" if path == "/transaction" else "failed", attempts, http_status
        )
        assert all(call[0] == path for call in recipient.calls)
        if recipient.payloads:
            assert b'"value": 13.400' in recipient.payloads[0]
        if mode == "transaction":
            posted = recipient.calls[0][1]
            assert first["bundle"]["type"] == "collection" and posted["type"] == "transaction"
            for entry in posted["entry"]:
                resource = entry["resource"]
                assert entry["request"] == {"method": "PUT", "url": f"{resource['resourceType']}/{resource['id']}"}
            assert posted["entry"][-1]["resource"]["subject"]["reference"] == posted["entry"][0]["fullUrl"]
        if path == "/status/503":
            other = send(client, sample().replace("DEMO-CONTROL", "ANOTHER"))
            assert recipient.calls[0][2] == recipient.calls[1][2]
            assert recipient.calls[0][2] != recipient.calls[2][2]
            assert other["bundle"]["entry"][0]["resource"]["id"] == first["bundle"]["entry"][0]["resource"]["id"]


def test_network_policy(monkeypatch):
    async def exercise():
        loop = asyncio.get_running_loop()
        original = loop.getaddrinfo

        async def dns(host, port, **kwargs):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", port))]

        monkeypatch.setattr(loop, "getaddrinfo", dns)
        url, headers, extensions = await engine.delivery_address("https://approved.example/fhir", False)
        assert url.host == "8.8.8.8"
        assert headers == {"Host": "approved.example"}
        assert extensions == {"sni_hostname": "approved.example"}
        monkeypatch.setattr(loop, "getaddrinfo", original)
        with pytest.raises(ValueError, match="public unicast"):
            await engine.delivery_address("https://127.0.0.1/fhir", False)
        with pytest.raises(ValueError, match="public unicast"):
            await engine.delivery_address("https://[::1]/fhir", False)
        with pytest.raises(ValueError, match="public unicast"):
            await engine.delivery_address("https://[::ffff:127.0.0.1]/fhir", False)

    asyncio.run(exercise())


def test_existing_destination_schema_migration(tmp_path):
    import sqlite3
    path = tmp_path / "legacy.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE destinations(id INTEGER PRIMARY KEY,name TEXT,url TEXT,enabled INTEGER)")
        db.execute("INSERT INTO destinations VALUES(7,'Existing','https://example.org',0)")
    with TestClient(engine.create_app(path, mllp_port=0)) as client:
        destinations = client.get("/api/destinations").json()
        assert next(item for item in destinations if item["id"] == 7)["mode"] == "collection"


def test_mllp_sends_ack_before_routing(app, monkeypatch):
    from threading import Event

    received_ack = Event()

    async def blocked_route(app, message_id, retry=False, *, pending_only=False):
        assert await asyncio.to_thread(received_ack.wait, 5)

    monkeypatch.setattr(engine, "route", blocked_route)
    with TestClient(app), socket.create_connection(("127.0.0.1", app.state.mllp_port), timeout=2) as client:
        client.sendall(START + sample().encode() + END)
        try:
            assert "MSA|AA|DEMO-CONTROL" in read_ack(client)
        finally:
            received_ack.set()


def test_restart_recovers_pending_but_leaves_ambiguous_delivery_for_manual_retry(app, recipient, monkeypatch):
    from time import monotonic

    target = "https://approved.example/recover"
    monkeypatch.setenv("FORGE_EXTERNAL_DELIVERY", "1")
    monkeypatch.setenv("FORGE_ALLOWED_URLS", target)

    async def controlled_address(url, local_demo):
        return f"http://127.0.0.1:{recipient.server_port}/recover", {}, {}

    async def interrupted_before_claim(app, message_id, **kwargs):
        pass

    monkeypatch.setattr(engine, "delivery_address", controlled_address)
    with monkeypatch.context() as interruption:
        interruption.setattr(engine, "route", interrupted_before_claim)
        with TestClient(app) as client:
            assert client.post("/api/destinations", json={"name":"Fixture","url":target,"enabled":True}).status_code == 201
            first = send(client, sample())
            ambiguous = send(client, sample().replace("DEMO-CONTROL", "AMBIGUOUS"))
            assert first["deliveries"][0]["status"] == "pending"
            assert client.get("/api/stats").json()["pending"] == 2
        with engine.database(app) as db:
            db.execute("UPDATE deliveries SET status='sending' WHERE message_id=?", (ambiguous["id"],))

    with TestClient(engine.create_app(app.state.db, mllp_port=0)) as client:
        deadline = monotonic() + 5
        while client.get("/api/stats").json()["delivered"] == 0 and monotonic() < deadline:
            sleep(0.02)
        assert client.get(f"/api/messages/{first['id']}").json()["deliveries"][0]["status"] == "delivered"
        assert client.get(f"/api/messages/{ambiguous['id']}").json()["deliveries"][0]["status"] == "failed"
        assert len(recipient.calls) == 1
        assert client.post(f"/api/messages/{ambiguous['id']}/retry").json()["deliveries"][0]["status"] == "delivered"
        assert len(recipient.calls) == 2
