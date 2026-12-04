"""Bounded HL7 v2 ER7 parsing and original-mode acknowledgments."""
import re
from datetime import datetime, timezone
from uuid import uuid4

STRUCTURES = {
    "ADT^A01": "ADT_A01", "ADT^A04": "ADT_A01", "ADT^A08": "ADT_A01",
    "ORM^O01": "ORM_O01", "ORU^R01": "ORU_R01",
}
TYPES = tuple(STRUCTURES)
LIMIT = 256 * 1024
START, END = b"\x0b", b"\x1c\r"


class MessageError(ValueError):
    pass


class HeaderError(MessageError):
    pass


class Message:
    def __init__(self, raw):
        if any(ord(char) < 32 and char not in "\r\n\t" for char in raw):
            raise MessageError("Unsupported control character in HL7 payload")
        lines = raw.replace("\r\n", "\r").replace("\n", "\r").strip("\r").split("\r")
        header = lines[0]
        if not header.startswith("MSH") or len(header) < 9:
            raise MessageError("Expected an MSH header")
        self.sep = header[3]
        self.encoding = header[4:8]
        delimiters = self.sep + self.encoding
        if header[8] != self.sep or len(set(delimiters)) != 5 or any(
            not (33 <= ord(char) <= 126) or char.isalnum() for char in delimiters
        ):
            raise MessageError("Invalid MSH delimiters")
        self.component, self.repeat, self.escape, self.subcomponent = self.encoding
        self.rows = []
        for line in lines:
            parts = line.split(self.sep)
            if not re.fullmatch(r"[A-Z][A-Z0-9]{2}", parts[0]) or len(parts) < 2:
                raise MessageError("Invalid segment syntax")
            if parts[0] == "MSH":
                if self.rows:
                    raise MessageError("Only one MSH is supported")
                parts.insert(1, self.sep)
            self.rows.append(parts)
        msh = self.rows[0]
        self.event = self.field(msh, 9).split(self.component)
        self.kind = "^".join(self.event[:2])
        self.control = self.field(msh, 10)
        self.source = self.field(msh, 3)
        self.facility = self.field(msh, 4)
        self.vid = self.field(msh, 12).split(self.component)
        self.version = self.vid[0]

    @staticmethod
    def field(row, index):
        return row[index] if len(row) > index and row[index] != '""' else ""

    def decode(self, value):
        escapes = dict(zip("FSRET", (self.sep, self.component, self.repeat, self.escape, self.subcomponent)))
        return re.sub(re.escape(self.escape) + r"([FSRET])" + re.escape(self.escape),
                      lambda match: escapes[match[1]], value)

    def parts(self, value):
        return [self.decode(part) for part in value.split(self.component)]

    def all(self, name):
        return [row for row in self.rows if row[0] == name]

    def tree(self):
        return [{"segment": row[0], "fields": [
            {"field": number, "raw": value, "repetitions": [[
                [self.decode(part) for part in component.split(self.subcomponent)]
                for component in repetition.split(self.component)
            ] for repetition in value.split(self.repeat)] if not (row[0] == "MSH" and number <= 2) else [[[value]]]}
            for number, value in enumerate(row[1:], 1)
        ]} for row in self.rows]

    def processing_type(self):
        parts = self.field(self.rows[0], 11).split(self.component)
        if parts[0] not in ("P", "T", "D") or len(parts) > 2 or any(parts[1:]):
            raise HeaderError("MSH-11 must be P, T or D with no processing mode")
        return parts[0]

    def validate_header(self):
        msh = self.rows[0]
        if self.version not in ("2.5", "2.5.1") or len(self.vid) > 3:
            raise HeaderError("MSH-12.1 must be 2.5 or 2.5.1 with a valid VID")
        if self.kind not in TYPES:
            raise HeaderError("Unsupported MSH-9 message type or trigger")
        if len(self.event) > 3 or (len(self.event) == 3 and self.event[2] not in ("", STRUCTURES[self.kind])):
            raise HeaderError("MSH-9.3 does not match the supported message structure")
        if not any(part.strip() for part in self.parts(self.source)):
            raise HeaderError("MSH-3 sending application is required")
        if not self.control.strip() or len(self.control) > 20 or any(
            delimiter in self.control for delimiter in (self.component, self.repeat, self.subcomponent, "\t")
        ):
            raise HeaderError("MSH-10 must contain a message control ID of 1 to 20 characters")
        self.processing_type()
        if self.field(msh, 15) or self.field(msh, 16):
            raise HeaderError("MSH-15/16 enhanced acknowledgement negotiation is unsupported")
        if not self.field(msh, 7):
            raise HeaderError("MSH-7 is required")
        try:
            timestamp(self.field(msh, 7), allow_local=True)
        except MessageError as exc:
            raise HeaderError(f"MSH-7: {exc}") from exc

    def validate(self):
        self.validate_header()
        patients = self.all("PID")
        if len(patients) != 1 or not self.parts(self.field(patients[0], 3))[0].strip():
            raise MessageError("Exactly one PID with PID-3 is required")
        if not self.field(patients[0], 5):
            raise MessageError("PID-5 is required")
        visits = self.all("PV1")
        if len(visits) > 1 or (self.kind.startswith("ADT") and (not visits or not self.all("EVN"))):
            raise MessageError("ADT requires EVN and exactly one PV1")
        if visits and not self.field(visits[0], 2):
            raise MessageError("PV1-2 is required")
        if self.kind == "ORM^O01" and (not self.all("ORC") or not self.all("OBR")):
            raise MessageError("ORM requires ORC and OBR")
        if self.kind == "ORU^R01" and (not self.all("OBR") or not self.all("OBX")):
            raise MessageError("ORU requires OBR and OBX")
        seen_patient = False
        seen_order = False
        for row in self.rows:
            if row[0] == "PID":
                seen_patient = True
            if row[0] in ("PV1", "NK1", "ORC", "OBR", "OBX") and not seen_patient:
                raise MessageError(f"{row[0]} must follow PID")
            if row[0] == "ORC":
                seen_order = False
            if row[0] == "OBR":
                seen_order = True
            if row[0] == "SPM":
                raise MessageError("Specimen groups are outside the supported subset")
            if row[0] == "OBX" and self.kind == "ORU^R01" and not seen_order:
                raise MessageError("ORU OBX must follow its OBR")


def timestamp(value, date_only=False, allow_local=False):
    if not value:
        return None
    match = re.fullmatch(r"(\d{8})(?:(\d{4}|\d{6})(\.\d{1,4})?([+-]\d{4})?)?", value)
    if not match:
        raise MessageError("Invalid or unsupported HL7 date/time precision")
    day, clock, fraction, offset = match.groups()
    try:
        date = datetime.strptime(day, "%Y%m%d").date().isoformat()
        if not clock:
            return date
        if not offset and not (allow_local or date_only):
            raise MessageError("A timezone offset is required for mapped timestamps")
        if fraction and len(clock) != 6:
            raise MessageError("Fractional seconds require seconds precision")
        normalized = clock.ljust(6, "0") + (offset or "+0000")
        result = datetime.strptime(day + normalized, "%Y%m%d%H%M%S%z").isoformat()
        return date if date_only else result[:19] + (fraction or "") + (result[19:] if offset else "")
    except ValueError as exc:
        if isinstance(exc, MessageError):
            raise
        raise MessageError("Invalid HL7 date/time value") from exc


def ack(message, code):
    sep = message.sep if message else "|"
    encoding = message.encoding if message else r"^~\&"
    component = encoding[0]
    control = message.control if message else ""
    trigger = message.event[1] if message and len(message.event) >= 2 else ""
    processing = "P"
    if message:
        try:
            processing = message.processing_type()
        except HeaderError:
            pass
    fields = ["MSH", encoding, "FHIRForge", "", message.source if message else "",
              message.facility if message else "", datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S+0000"),
              "", component.join(("ACK", trigger, "ACK")) if trigger else "ACK",
              uuid4().hex[:20], processing,
              message.version if message and message.version in ("2.5", "2.5.1") else "2.5.1"]
    return sep.join(fields) + "\r" + sep.join(("MSA", code, control)) + "\r"
