import re
import socket
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from forge.hl7 import END, START
from forge.main import create_app
from test_engine import app, read_ack, sample, send


def field(raw, segment, number, value):
    rows = raw.split("\r")
    index = next(i for i, row in enumerate(rows) if row.startswith(segment + "|"))
    fields = rows[index].split("|")
    slot = number - 1 if segment == "MSH" else number
    fields.extend([""] * max(0, slot + 1 - len(fields)))
    fields[slot] = value
    rows[index] = "|".join(fields)
    return "\r".join(rows)


def patient(result):
    return result["bundle"]["entry"][0]["resource"]


def test_local_identity_collision_and_restart(app):
    raw = field(sample(), "PID", 3, "LOCAL-123^^^MRN^MR")
    with TestClient(app) as client:
        first = patient(send(client, raw))
        other_facility = patient(send(client, field(raw, "MSH", 4, "SECOND")))
        assert first["id"] != other_facility["id"]
        assert first["identifier"][0]["system"] != other_facility["identifier"][0]["system"]
        second_authority = field(field(raw, "MSH", 10, "SECOND-AUTH"), "PID", 3, "LOCAL-123^^^OTHER^MR")
        assert patient(send(client, second_authority))["id"] != first["id"]
    with TestClient(create_app(app.state.db, mllp_port=0)) as client:
        for kind in ("ADT^A08", "ORM^O01"):
            related = field(field(sample(kind), "MSH", 10, kind.replace("^", "-")), "PID", 3, "LOCAL-123^^^MRN^MR")
            assert patient(send(client, related))["id"] == first["id"]


@pytest.mark.parametrize("authority", [
    "MRN", "MRN&http://localhost/mrn&URI", "MRN&http://A.LOCALHOST./mrn&URI",
    "MRN&http://127.0.0.1/mrn&URI", "MRN&http://[::1]/mrn&URI",
    "MRN&http://10.1.2.3/mrn&URI", "MRN&http://169.254.1.2/mrn&URI",
    "MRN&http://[fe80::1]/mrn&URI", "MRN&http://ehr/mrn&URI",
    "MRN&http://ehr.local/mrn&URI", "MRN&https://example.org/mrn&URI",
    "MRN&1.2.3.4.5&ISO", "MRN&4cb7c300-6680-4327-be88-c183dd00d701&UUID", "",
])
def test_untrusted_authorities_keep_distinct_put_targets(app, authority, monkeypatch):
    from forge.transform import transaction_bundle
    monkeypatch.setenv("FORGE_TRUSTED_PATIENT_SYSTEMS", "http://localhost/mrn,http://127.0.0.1/mrn")
    raw = field(sample(), "PID", 3, f"LOCAL-123^^^{authority}^MR")
    with TestClient(app) as client:
        first = send(client, raw)["bundle"]
        second = send(client, field(raw, "MSH", 4, "OTHER-FACILITY"))["bundle"]
        assert first["entry"][0]["resource"]["id"] != second["entry"][0]["resource"]["id"]
        assert transaction_bundle(first)["entry"][0]["request"] != transaction_bundle(second)["entry"][0]["request"]


@pytest.mark.parametrize("authority", ["MRN&relative/path&URI", "MRN&http://bad:abc/mrn&URI",
                                       "MRN&http://[::1]extra/mrn&URI",
                                       "MRN&1.40.2&ISO", "MRN&wrong&UUID", "MRN&&ISO"])
def test_invalid_authorities_reject(app, authority):
    with TestClient(app) as client:
        result = send(client, field(sample(), "PID", 3, f"LOCAL-123^^^{authority}^MR"))
        assert result["bundle"] is None and "PID-3.4" in result["error"]


@pytest.mark.parametrize(("authority", "system"), [
    ("MRN&HTTPS://Example.ORG.:443/mrn&URI", "https://example.org/mrn"),
    ("MRN&4CB7C300-6680-4327-BE88-C183DD00D701&UUID", "urn:uuid:4cb7c300-6680-4327-be88-c183dd00d701"),
])
def test_explicit_trust_uses_normalized_system(app, authority, system, monkeypatch):
    monkeypatch.setenv("FORGE_TRUSTED_PATIENT_SYSTEMS", system)
    raw = field(sample(), "PID", 3, f"LOCAL-123^^^{authority}^MR")
    with TestClient(app) as client:
        first = patient(send(client, raw))
        second = patient(send(client, field(raw, "MSH", 4, "OTHER-FACILITY")))
        assert first["id"] == second["id"]
        assert first["identifier"][0]["system"] == system


@pytest.mark.parametrize(("number", "sender"), [(3, ""), (4, ""), (3, "EHR~OTHER"),
                                               (4, "SITE^1.2.3"), (4, "SITE^1.2.3^ISO^EXTRA"), (4, "SITE&SECTION")])
def test_unsafe_sender_is_rejected(app, number, sender, monkeypatch):
    monkeypatch.delenv("FORGE_TRUSTED_PATIENT_SYSTEMS", raising=False)
    raw = field(sample(), "PID", 3, "LOCAL-123^^^MRN^MR")
    with TestClient(app) as client:
        result = send(client, field(raw, "MSH", number, sender))
        assert result["bundle"] is None and f"MSH-{number}" in result["error"]


def test_structured_scope_and_uri_normalization(app, monkeypatch):
    monkeypatch.delenv("FORGE_TRUSTED_PATIENT_SYSTEMS", raising=False)
    source = field(sample(), "PID", 3, "LOCAL-123^^^MRN&HTTP://LOCALHOST.:80/mrn&URI^MR")
    with TestClient(app) as client:
        first = field(field(source, "MSH", 3, "AB"), "MSH", 4, "C")
        other = field(field(source, "MSH", 3, "A"), "MSH", 4, "BC")
        normalized = first.replace("HTTP://LOCALHOST.:80/mrn", "http://localhost/mrn")
        normalized = field(field(normalized, "MSH", 4, "C^^"), "MSH", 10, "NORMALIZED")
        assert patient(send(client, first))["id"] == patient(send(client, normalized))["id"]
        assert patient(send(client, other))["id"] != patient(send(client, field(first, "MSH", 10, "SAME-SENDER")))["id"]


def test_global_and_missing_authorities(app, monkeypatch):
    monkeypatch.setenv("FORGE_TRUSTED_PATIENT_SYSTEMS", "urn:oid:1.2.3.4.5")
    raw = sample()
    with TestClient(app) as client:
        original = patient(send(client, raw))
        switched = field(field(raw, "MSH", 4, "SECOND"), "MSH", 3, "ANOTHER-EHR")
        assert patient(send(client, switched))["id"] == original["id"]
        conflicting = field(field(switched, "MSH", 10, "OID-OTHER"), "PID", 3, "SYN-1042^^^DEMO&1.2.3.4.6&ISO^MR")
        assert patient(send(client, conflicting))["id"] != original["id"]
        multiple = field(field(raw, "MSH", 10, "MULTIPLE"), "PID", 3, "SYN-1042^^^DEMO&1.2.3.4.5&ISO^MR~ALT")
        entry = patient(send(client, multiple))
        assert entry["id"] == original["id"]
        assert [ident["value"] for ident in entry["identifier"]] == ["SYN-1042", "ALT"]
        local = field(field(raw, "MSH", 10, "NO-AUTH"), "PID", 3, "SYN-1042")
        assert patient(send(client, local))["id"] != patient(send(client, field(local, "MSH", 4, "SECOND")))["id"]
        unsafe = field(local, "MSH", 4, "")
        rejected = send(client, unsafe)
        assert rejected["bundle"] is None and "MSH-4" in rejected["error"]
        malformed = field(field(raw, "MSH", 10, "INVALID-OID"),
                          "PID", 3, "SYN-1042^^^DEMO&1." + "9" * 5000 + "&ISO^MR")
        rejected = send(client, malformed)
        assert rejected["bundle"] is None and "PID-3.4" in rejected["error"]


@pytest.mark.parametrize(("number","value","code"), [
    (11,"Z","AR"), (11,"T^A","AR"), (15,"AL","AR"), (16,"AL","AR"),
    (9,"ORU^R01^ADT_A01","AR"), (10,"","AR"), (12,"2.5.1^USA","AA"),
    (12,"2.5^USA","AA"), (9,"ORU^R01^ORU_R01","AA"),
])
@pytest.mark.parametrize("transport", ["HTTP", "MLLP"])
def test_header_profile(app, number, value, code, transport):
    raw = field(sample(), "MSH", number, value)
    control = value if number == 10 else "DEMO-CONTROL"
    with TestClient(app) as client:
        if transport == "HTTP":
            result = send(client, raw)
            ack = result["ack"]
            assert (result["bundle"] is not None) == (code == "AA")
        else:
            with socket.create_connection(("127.0.0.1",app.state.mllp_port),timeout=5) as conn:
                conn.sendall(START + raw.encode() + END)
                ack = read_ack(conn)
        assert f"\rMSA|{code}|{control}\r" in ack


@pytest.mark.parametrize("value", ["9007199254740993", "0." + "0"*400 + "1", "9"*400, "NaN", "Infinity", "1e3", "1,23"])
def test_unrepresentable_observation_is_rejected(app, value):
    with TestClient(app) as client:
        result = send(client, field(sample(), "OBX", 5, value))
        assert result["bundle"] is None
        assert "OBX-5" in result["error"]
        assert "MSA|AE|" in result["ack"]


@pytest.mark.parametrize("value", ["13.4", "13.400", "-0.125", "9007199254740991", "0.00000000000000000001"])
def test_observation_roundtrip(app, value):
    with TestClient(app) as client:
        result = send(client, field(sample(), "OBX", 5, value))
        assert result["status"] == "transformed", result["error"]
        exported = client.get(f"/api/messages/{result['id']}").text
        token = re.search(r'"valueQuantity":\{"value":(-?[\d.eE+-]+)', exported)
        assert token and Decimal(token[1]) == Decimal(value)
        assert Decimal(token[1]).as_tuple() == Decimal(value).as_tuple()
        raw_export = client.get(f"/api/messages/{result['id']}").json()["bundle_json"]
        display_token = re.search(r'"valueQuantity":\s*\{\s*"value":\s*(-?[\d.eE+-]+)', raw_export)
        assert display_token and display_token[1] == token[1]


def test_observation_performer_uses_source_identity(app):
    raw = field(sample(), "OBX", 16, "LAB-TECH^Rao^Leela")
    with TestClient(app) as client:
        data = send(client, raw)
        entries = data["bundle"]["entry"]
        observation = next(entry["resource"] for entry in entries if entry["resource"]["resourceType"] == "Observation")
        performer = next(entry["resource"] for entry in entries if entry["fullUrl"] == observation["performer"][0]["reference"])
        assert performer["resourceType"] == "Practitioner"
        assert performer["identifier"][0]["value"] == "LAB-TECH"


@pytest.mark.parametrize("scenario", ["single", "multiple", "trailing-orc", "missing-obr", "orphan-obr", "interrupted", "conflicting-order-id"])
def test_orm_groups(app, scenario):
    original = sample("ORM^O01").strip("\r")
    rows = original.split("\r")
    prefix = "\r".join(rows[:-2])
    orc, obr = rows[-2:]
    second_orc, second_obr = (row.replace("ORDER-101", "ORDER-102").replace("LAB-405", "LAB-406") for row in (orc, obr))
    trailing = {
        "single": [orc, obr], "multiple": [orc, obr, second_orc, second_obr],
        "trailing-orc": [orc, obr, second_orc], "missing-obr": [orc],
        "orphan-obr": [obr, orc, obr], "interrupted": [orc, second_orc, second_obr],
        "conflicting-order-id": [orc, second_obr],
    }
    with TestClient(app) as client:
        result = send(client, "\r".join([prefix, *trailing[scenario]]))
        if scenario in ("single", "multiple"):
            assert "MSA|AA|" in result["ack"]
            assert sum(e["resource"]["resourceType"] == "ServiceRequest" for e in result["bundle"]["entry"]) == (
                1 if scenario == "single" else 2
            )
        else:
            assert result["bundle"] is None
            assert re.search("ORC|OBR", result["error"])
            assert "MSA|AE|" in result["ack"]
