"""Map supported clinical content into an independently validated R4 Bundle."""
import json
import os
import re
from decimal import Decimal
from ipaddress import ip_address
from urllib.parse import quote, urlsplit
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5
from warnings import catch_warnings, filterwarnings

from fhircraft import R4

from .hl7 import MessageError, timestamp

MODELS = {model.__name__: model for model in (
    R4.Patient, R4.Encounter, R4.Practitioner, R4.ServiceRequest, R4.Observation, R4.DiagnosticReport
)}

SYSTEMS = {"LN": "http://loinc.org", "SCT": "http://snomed.info/sct",
           "UCUM": "http://unitsofmeasure.org", "ICD10": "http://hl7.org/fhir/sid/icd-10"}
OBS_STATUS = {"F": "final", "P": "preliminary", "C": "corrected",
              "X": "cancelled", "R": "preliminary", "S": "preliminary", "I": "registered"}
REPORT_STATUS = {"F": "final", "P": "preliminary", "C": "corrected",
                 "X": "cancelled", "A": "partial", "R": "preliminary", "I": "registered"}


def universal_system(universal, kind, field):
    if universal and kind:
        if kind == "ISO" and re.fullmatch(r"[0-2](?:\.(?:0|[1-9][0-9]*))+", universal):
            arcs = universal.split(".")
            if arcs[0] == "2" or (len(arcs[1]) <= 2 and int(arcs[1]) <= 39):
                return "urn:oid:" + universal
        if kind == "UUID" and re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", universal):
            try:
                return "urn:uuid:" + str(UUID(universal))
            except ValueError:
                pass
        if kind in ("URI", "URN") and not re.search(r"[\x00-\x20\x7f\\<>\"]|%(?![0-9A-Fa-f]{2})", universal):
            try:
                uri = urlsplit(universal)
                if uri.scheme == "urn" and not uri.netloc and re.fullmatch(
                    r"[a-zA-Z0-9][a-zA-Z0-9-]{0,31}:.+", uri.path
                ):
                    namespace, value = uri.path.split(":", 1)
                    if namespace.lower() in ("oid", "uuid"):
                        return universal_system(value, {"oid": "ISO", "uuid": "UUID"}[namespace.lower()], field)
                    return universal
                if (kind == "URI" and uri.scheme in ("http", "https")
                        and uri.hostname and uri.username is None and not uri.netloc.endswith(":")):
                    if uri.netloc.startswith("[") and not re.fullmatch(r"\[[^\]]+\](?::[0-9]+)?", uri.netloc):
                        raise ValueError("Invalid bracketed host")
                    port = uri.port
                    host = uri.hostname.rstrip(".")
                    try:
                        address = ip_address(host)
                    except ValueError:
                        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*", host):
                            raise ValueError("Invalid DNS name")
                    else:
                        host = f"[{address.compressed}]" if address.version == 6 else str(address)
                    default_port = 443 if uri.scheme == "https" else 80
                    netloc = host + (f":{port}" if port is not None and port != default_port else "")
                    return uri._replace(netloc=netloc).geturl()
            except ValueError:
                pass
    raise MessageError(f"{field} has an invalid or unsupported universal assigning authority")


def hd_parts(message, value, separator, field):
    components = [message.decode(part).strip() for part in value.split(separator)]
    if (len(components) > 3 or message.repeat in value
            or (separator == message.component and message.subcomponent in value)
            or any(ord(char) < 32 for part in components for char in part)):
        raise MessageError(f"{field} has ambiguous HD components")
    namespace, universal, kind = (components + ["", "", ""])[:3]
    system = universal_system(universal, kind, field) if universal or kind else None
    return namespace, system


def eligible_global_system(system):
    if system.startswith(("urn:oid:", "urn:uuid:")):
        return True
    uri = urlsplit(system)
    host = uri.hostname or ""
    labels = host.split(".")
    # Trust only named HTTP(S) authorities with a DNS-style public suffix.
    # This is a syntax filter. The explicit allowlist is the trust decision.
    return (uri.scheme in ("http", "https") and len(labels) > 1
            and labels[-1].isalpha()
            and labels[-1] not in {"localhost", "local", "localdomain", "internal", "lan",
                                   "test", "example", "invalid", "onion", "arpa"}
            and not uri.query and not uri.fragment)


def identifier_system(message, authority):
    namespace, system = hd_parts(message, authority, message.subcomponent, "PID-3.4")
    trusted = {value.strip() for value in os.getenv("FORGE_TRUSTED_PATIENT_SYSTEMS", "").split(",")}
    if system and system in trusted and eligible_global_system(system):
        return system
    senders = []
    for field, value in (("MSH-3", message.source), ("MSH-4", message.facility)):
        sender = hd_parts(message, value, message.component, field)
        if not any(sender):
            raise MessageError(f"{field} is required to scope a local PID-3 identifier")
        senders.append(sender)
    authority_key = json.dumps([senders, namespace, system],
                               separators=(",", ":"))
    suffix = ":" + quote(namespace, safe="") if namespace else ""
    return "urn:fhirforge:hl7v2:authority:" + str(uuid5(NAMESPACE_URL, authority_key)) + suffix


def orm_orders(message):
    pending = None
    count = 0
    for row in message.rows:
        segment = row[0]
        if segment == "ORC":
            if pending is not None:
                raise MessageError(f"ORM order {count}: ORC has no OBR before the next ORC")
            count += 1
            if message.field(row, 1) != "NW":
                raise MessageError(f"ORM order {count}: supported ORC-1 is NW (new order)")
            pending = row
        elif segment == "OBR":
            if pending is None:
                raise MessageError("ORM OBR has no preceding unmatched ORC")
            for index in (2, 3):
                orc_id = message.field(pending, index)
                obr_id = message.field(row, index)
                if orc_id and obr_id and message.parts(orc_id.rstrip(message.component)) != message.parts(
                    obr_id.rstrip(message.component)
                ):
                    raise MessageError(f"ORM order {count}: ORC-{index} conflicts with OBR-{index}")
            if not message.parts(message.field(row, 4))[0]:
                raise MessageError(f"ORM order {count}: OBR-4 service code is required")
            yield pending, row
            pending = None
        elif pending is not None:
            raise MessageError(f"ORM order {count}: expected OBR immediately after ORC, found {segment}")
        elif segment != "NTE" and (count or segment not in {"MSH", "PID", "PV1", "NK1"}):
            raise MessageError(f"ORM {segment} is outside the supported order profile at this position")
    if pending is not None:
        raise MessageError(f"ORM order {count}: final ORC has no OBR")


def observation_number(value):
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)", value):
        raise MessageError("OBX-5 is not a valid supported NM value")
    number = Decimal(value)
    if abs(number) > 2**53 - 1 or Decimal(str(float(number))) != number:
        raise MessageError("OBX-5 NM exceeds the supported numeric range or exact JSON precision")
    if number != number.to_integral_value() and len(number.normalize().as_tuple().digits) > 15:
        raise MessageError("OBX-5 NM exceeds the supported JSON precision of 15 significant decimal digits")
    return number


def validate_bundle(bundle):
    if bundle["type"] != "collection" or not bundle["entry"]:
        raise MessageError("Expected a nonempty collection Bundle")
    entries = bundle["entry"]
    urls = {entry["fullUrl"] for entry in entries}
    if len(urls) != len(entries):
        raise MessageError("FHIR fullUrl values must be unique")

    def check(value):
        if isinstance(value, dict):
            if "reference" in value and value["reference"] not in urls:
                raise MessageError("FHIR reference does not resolve within the Bundle")
            for child in value.values():
                check(child)
        elif isinstance(value, list):
            for child in value:
                check(child)

    check(bundle)
    with catch_warnings():
        filterwarnings("ignore", message=r"\[dom-6\].*")
        for entry in entries:
            resource = entry["resource"]
            MODELS[resource["resourceType"]].model_validate(resource)
        model = R4.Bundle.model_validate(bundle)
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def transform(message):
    f = message.field
    parts = message.parts
    entries = []

    def add(kind, identity=None, **fields):
        identity = str(identity or uuid4())
        url = "urn:uuid:" + identity
        entries.append({"fullUrl": url, "resource": {
            "resourceType": kind, "id": identity,
            **{key: value for key, value in fields.items() if value is not None}
        }})
        return {"reference": url}

    def coding(value):
        code, display, system = (parts(value) + ["", "", ""])[:3]
        if not code:
            raise MessageError("A clinical code is required")
        result = {"code": code}
        if display:
            result["display"] = display
        if system:
            result["system"] = SYSTEMS.get(system, system if ":" in system else
                                           "urn:fhirforge:hl7v2:coding-system:" + system)
        return {"coding": [result]}

    def name(value, practitioner=False):
        components = value.split(message.component)
        family_index = 1 if practitioner else 0
        family = ""
        if len(components) > family_index:
            family = message.decode(components[family_index].split(message.subcomponent)[0])
        given = [message.decode(part) for part in components[family_index + 1:family_index + 3] if part]
        return {**({"family": family} if family else {}), **({"given": given} if given else {})}

    pid = message.all("PID")[0]
    identifiers = []
    for repetition in f(pid, 3).split(message.repeat):
        components = repetition.split(message.component)
        value, _, _, authority = (components + ["", "", ""])[:4]
        value = message.decode(value)
        if value:
            identifiers.append({"value": value, "system": identifier_system(message, authority)})
    contacts = []
    for kin in message.all("NK1"):
        contact = name(f(kin, 2))
        if contact:
            contacts.append({"name": contact})
    primary = identifiers[0]
    patient_key = json.dumps([primary["system"], primary["value"]], separators=(",", ":"))
    patient_id = uuid5(NAMESPACE_URL, "urn:fhirforge:patient:" + patient_key)
    patient = add("Patient", identity=patient_id, identifier=identifiers,
                  name=[n for value in f(pid, 5).split(message.repeat) if (n := name(value))] or None,
                  gender={"M": "male", "F": "female", "O": "other", "U": "unknown",
                          "A": "other", "N": "unknown"}.get(f(pid, 8)),
                  birthDate=timestamp(f(pid, 7), date_only=True), contact=contacts or None)

    practitioners = {}

    def practitioner(value):
        components = parts(value.split(message.repeat)[0])
        if not components[0]:
            return None
        key = value.split(message.repeat)[0]
        if key not in practitioners:
            person = name(key, practitioner=True)
            practitioners[key] = add("Practitioner", identifier=[{"value": components[0]}],
                                     name=[person] if person else None)
        return practitioners[key]

    visit = None
    for pv1 in message.all("PV1"):
        provider = practitioner(f(pv1, 7))
        start, end = timestamp(f(pv1, 44)), timestamp(f(pv1, 45))
        period = {key: value for key, value in (("start", start), ("end", end)) if value}
        visit_id = parts(f(pv1, 19))[0]
        visit_class = {"I": "IMP", "O": "AMB", "E": "EMER", "P": "PRENC"}.get(f(pv1, 2))
        visit = add("Encounter", status="finished" if end else
                    "in-progress" if start or message.kind == "ADT^A01" else "unknown",
                    subject=patient, period=period or None,
                    identifier=[{"value": visit_id}] if visit_id else None,
                    participant=[{"individual": provider}] if provider else None,
                    **{"class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": visit_class}
                       if visit_class else {"system": "http://terminology.hl7.org/CodeSystem/v2-0004", "code": f(pv1, 2)}})

    report = None

    def finish_report():
        if report:
            if not report["result"]:
                raise MessageError("Each supported ORU OBR must have at least one OBX")
            add("DiagnosticReport", **report)

    if message.kind == "ORM^O01":
        for order, row in list(orm_orders(message)):
            status = {"IP": "active", "SC": "active", "CM": "completed", "CA": "revoked",
                      "DC": "revoked", "HD": "on-hold", "ER": "entered-in-error"}.get(f(order, 5))
            ids = [parts(f(row, index) or f(order, index))[0] for index in (2, 3)]
            if not any(ids):
                raise MessageError("ORM requires a placer or filler order number")
            add("ServiceRequest", status=status or ("active" if f(order, 1) == "NW" else "unknown"),
                intent="order", code=coding(f(row, 4)), subject=patient, encounter=visit,
                identifier=[{"value": value} for value in dict.fromkeys(ids) if value],
                requester=practitioner(f(row, 16) or f(order, 12)), authoredOn=timestamp(f(order, 9)))
    for row in message.rows:
        if row[0] == "OBR" and message.kind == "ORU^R01":
            finish_report()
            report = dict(status=REPORT_STATUS.get(f(row, 25), "unknown"), code=coding(f(row, 4)),
                          subject=patient, encounter=visit, effectiveDateTime=timestamp(f(row, 7)), result=[])
        if row[0] == "OBX" and message.kind == "ORU^R01":
            datatype, value = f(row, 2), f(row, 5)
            if message.repeat in value:
                raise MessageError("Repeating OBX-5 values are outside the supported subset")
            status = OBS_STATUS.get(f(row, 11))
            if not status:
                raise MessageError("Missing or unsupported OBX-11 result status")
            result = {}
            if value and datatype == "NM":
                quantity = {"value": observation_number(value)}
                unit, label, system = (parts(f(row, 6)) + ["", "", ""])[:3]
                if unit:
                    quantity["unit"] = label or unit
                if unit and system == "UCUM":
                    quantity.update(system=SYSTEMS["UCUM"], code=unit)
                result["valueQuantity"] = quantity
            elif value and datatype in ("ST", "TX", "FT"):
                result["valueString"] = message.decode(value)
            elif value and datatype in ("CE", "CWE"):
                result["valueCodeableConcept"] = coding(value)
            elif value:
                raise MessageError("Unsupported OBX-2 datatype")
            performers = [practitioner(value) for value in f(row, 16).split(message.repeat)]
            report["result"].append(add("Observation", status=status, code=coding(f(row, 3)),
                                        subject=patient, encounter=visit,
                                        effectiveDateTime=timestamp(f(row, 14)),
                                        performer=[item for item in performers if item] or None, **result))
    finish_report()
    bundle = validate_bundle({"resourceType": "Bundle", "id": str(uuid4()), "type": "collection", "entry": entries})
    for source, exported in zip(entries, bundle["entry"], strict=True):
        quantity = source["resource"].get("valueQuantity")
        if quantity and Decimal(str(exported["resource"]["valueQuantity"]["value"])) != quantity["value"]:
            raise MessageError("OBX-5 NM cannot be serialized without changing its value")
        if quantity:
            exported["resource"]["valueQuantity"]["value"] = quantity["value"]
    return bundle


def transaction_bundle(collection):
    """Use stable PUT targets so an uncertain delivery can be retried."""
    entries = []
    for entry in collection["entry"]:
        resource = entry["resource"]
        entries.append({**entry, "request": {
            "method": "PUT", "url": f"{resource['resourceType']}/{resource['id']}"
        }})
    return {**collection, "type": "transaction", "entry": entries}


def successful_transaction_response(body, expected_entries):
    if not isinstance(body, dict) or body.get("resourceType") != "Bundle" or body.get("type") != "transaction-response":
        return False
    entries = body.get("entry")
    if not isinstance(entries, list) or len(entries) != expected_entries:
        return False
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("response"), dict):
            return False
        status = str(entry["response"].get("status", "")).split()
        if not status or status[0] not in ("200", "201", "204"):
            return False
    return True
