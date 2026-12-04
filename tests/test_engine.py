import json
from decimal import Decimal
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread
from time import monotonic, sleep

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from fhircraft import R4
from pydantic import ValidationError

from forge.hl7 import END, START, Message, MessageError, TYPES, ack
from forge.main import DEMO_FAILURE, DEMO_URL, create_app
from forge.transform import transform, validate_bundle

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def sample(kind="ORU^R01"):
    return (EXAMPLES / (kind.replace("^", "-") + ".hl7")).read_text().replace("\n", "\r")


def send(client, raw, content="text/plain"):
    response = client.post("/api/messages", content=raw, headers={"Content-Type": content})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / "test.sqlite", mllp_port=0)


@pytest.mark.parametrize(("kind", "expected"), [
    ("ADT^A01", {"Patient", "Encounter", "Practitioner"}),
    ("ADT^A04", {"Patient", "Encounter", "Practitioner"}),
    ("ADT^A08", {"Patient", "Encounter", "Practitioner"}),
    ("ORM^O01", {"Patient", "Encounter", "Practitioner", "ServiceRequest"}),
    ("ORU^R01", {"Patient", "Encounter", "Practitioner", "Observation", "DiagnosticReport"}),
])
def test_workflows(kind, expected):
    assert kind in TYPES
    msg = Message(sample(kind))
    msg.validate()
    bundle = transform(msg)
    resources = {e["resource"]["resourceType"]:e["resource"] for e in bundle["entry"]}
    assert set(resources) == expected
    assert resources["Patient"]["identifier"][0]["value"] == "SYN-1042"
    assert resources["Patient"]["birthDate"] == "1992-08-17"
    assert resources["Encounter"]["subject"]["reference"] == bundle["entry"][0]["fullUrl"]
    if kind == "ADT^A01":
        assert resources["Encounter"]["period"]["start"] == "2026-12-04T09:00:00+05:30"
    if kind == "ORM^O01":
        assert resources["ServiceRequest"]["status"] == "active"
    if kind == "ORU^R01":
        observation = resources["Observation"]
        assert observation["valueQuantity"]["value"] == Decimal("13.4")
        assert observation["valueQuantity"]["system"] == "http://unitsofmeasure.org"
        assert observation["code"]["coding"][0]["system"] == "http://loinc.org"
        ref = next(e["fullUrl"] for e in bundle["entry"] if e["resource"]["resourceType"] == "Observation")
        assert resources["DiagnosticReport"]["result"] == [{"reference":ref}]


def test_parser_and_ack():
    msg = Message(sample().replace("SYN-1042", "SYN-1042~ALT-9"))
    tree = msg.tree()
    assert tree[0]["fields"][0]["raw"] == "|"
    pid = next(item for item in tree if item["segment"]=="PID")
    assert len(pid["fields"][2]["repetitions"]) == 2
    assert "\rMSA|AA|DEMO-CONTROL\r" in ack(msg, "AA")
    assert "|ACK^R01^ACK|" in ack(msg, "AA")
    assert "\rMSA|AR|" in ack(None, "AR")
    alternate = Message(sample().replace("|", "!"))
    assert alternate.kind == "ORU^R01"
    assert "\rMSA!AE!DEMO-CONTROL" in ack(alternate, "AE")
    with pytest.raises(MessageError, match="delimiters"):
        Message(sample().replace("^~\\&", "^^\\&", 1))


def test_fhir_validation():
    assert ".R4." in R4.Bundle.__module__
    bundle = transform(Message(sample()))
    encounter = next(entry["resource"] for entry in bundle["entry"]
                     if entry["resource"]["resourceType"] == "Encounter")
    encounter.pop("status")
    with pytest.raises(ValidationError):
        validate_bundle(bundle)
    encounter["subject"]["reference"] = "urn:uuid:missing"
    with pytest.raises(MessageError, match="resolve"):
        validate_bundle(bundle)


@pytest.mark.parametrize("raw", ["malformed", sample().replace("SYN-1042",""),
                                 sample().replace("ORU^R01","MDM^T02"),
                                 sample().replace("13.4","non-numeric")])
def test_invalid_messages(app, raw):
    with TestClient(app) as client:
        result=send(client,raw)
        assert result["status"] == "failed"
        code = "AR" if raw == "malformed" or "MDM^T02" in raw else "AE"
        assert "MSA|" + code in result["ack"]
        assert result["error"] and result["bundle"] is None
        assert client.post(f"/api/messages/{result['id']}/retry").status_code == 409


def test_api_duplicate_concurrency_persistence(app):
    with TestClient(app) as client:
        raw = sample()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _:send(client,raw), range(4)))
        original = next(item for item in results if item["status"]=="transformed")
        duplicates = [item for item in results if item["status"]=="duplicate"]
        assert len(duplicates)==3
        assert all(item["duplicate_of"]==original["id"] for item in duplicates)
        conflict = send(client,raw.replace("13.4","15"))
        assert conflict["status"] == "duplicate"
        assert "MSA|AE" in conflict["ack"]
        assert client.get("/api/messages?q=DEMO&kind=ORU%5ER01").json()[0]["id"] == conflict["id"]
        assert len(client.get("/api/resources?q=Observation").json()) == 1
        assert client.get("/api/stats").json()["received"] == 5
        uploaded = send(client,raw.replace("DEMO-CONTROL","UPLOADED"),"application/octet-stream")
        assert uploaded["transport"] == "File"
        assert client.post("/api/messages",content=b"x"*262145,headers={"Content-Type":"text/plain"}).status_code == 413
        assert client.post("/api/messages",json={}).status_code==415
        assert client.post("/api/destinations",json={"name":"X","url":"http://127.0.0.1:12345/"}).status_code==422
        assert client.post("/api/messages",content=raw,headers={"Content-Type":"text/plain","Origin":"https://example.org"}).status_code==403
    restarted = create_app(app.state.db,mllp_port=0)
    with TestClient(restarted) as client:
        assert client.get(f"/api/messages/{original['id']}").json()["bundle"] == original["bundle"]
        assert client.get("/api/stats").json()["duplicate"] == 4


def read_ack(conn):
    buffer = b""
    while not buffer.endswith(END):
        chunk = conn.recv(4096)
        assert chunk
        buffer += chunk
    assert buffer.startswith(START)
    return buffer[1:-2].decode()


def test_mllp_split_frames_and_ack(app):
    with TestClient(app) as client, socket.create_connection(("127.0.0.1",app.state.mllp_port),timeout=5) as conn:
        raw = sample("ADT^A01").encode()
        conn.sendall(START+raw[:17])
        conn.sendall(raw[17:]+END[:1])
        conn.sendall(END[1:])
        assert "MSA|AA|DEMO-CONTROL" in read_ack(conn)
        conn.sendall(START+raw+END)
        assert "MSA|AA|DEMO-CONTROL" in read_ack(conn)
        conn.sendall(b"unframed"+END)
        assert "MSA|AR|" in read_ack(conn)
        assert [row["transport"] for row in client.get("/api/messages").json()]==["MLLP","MLLP"]


def test_real_http_delivery_and_retry(app, monkeypatch):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1",0))
        port=listener.getsockname()[1]
    monkeypatch.setenv("FORGE_HTTP_PORT",str(port))
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,log_level="error"))
    thread=Thread(target=server.run,daemon=True)
    thread.start()
    try:
        deadline=monotonic()+5
        while not server.started and monotonic()<deadline:
            sleep(0.02)
        assert server.started
        with httpx.Client(base_url=f"http://127.0.0.1:{port}",timeout=10) as client:
            assert client.patch("/api/destinations/1",json={"enabled":True}).status_code==200
            failure=client.post("/api/destinations",json={"name":"503 test","url":DEMO_FAILURE,"enabled":True})
            assert failure.status_code==201, failure.text
            message=send(client,sample())
            receipt=client.get("/api/demo").json()
            assert len(receipt)==1
            assert message["deliveries"][0]["status"]=="delivered"
            assert message["deliveries"][1]["attempts"]==2
            assert message["deliveries"][1]["http_status"]==503
            assert client.get("/api/messages?status=queue").json()[0]["id"]==message["id"]
            retried=client.post(f"/api/messages/{message['id']}/retry").json()
            assert retried["deliveries"][0]["attempts"]==1
            assert retried["deliveries"][1]["attempts"]==4
            assert len(client.get("/api/demo").json())==1
            assert send(client,sample())["status"]=="duplicate"
            key=receipt[0]["key"]
            response=client.post("/api/demo",content=json.dumps(message["bundle"]),headers={"Idempotency-Key":key})
            assert response.status_code==200
            with socket.create_connection(("127.0.0.1",app.state.mllp_port),timeout=10) as conn:
                conn.sendall(START+sample().replace("DEMO-CONTROL","MLLP-DELIVERY").encode()+END)
                assert "MSA|AA|MLLP-DELIVERY" in read_ack(conn)
            deadline = monotonic() + 5
            while client.get("/api/stats").json()["delivered"] < 2 and monotonic() < deadline:
                sleep(0.02)
            assert len(client.get("/api/demo").json())==2
            assert client.get("/api/stats").json()["delivered"]==2
    finally:
        server.should_exit=True
        thread.join(timeout=10)
