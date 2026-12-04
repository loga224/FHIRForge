"""Local HTTP API, SQLite ledger, routing, and MLLP lifecycle."""
import asyncio
import hashlib
import ipaddress
import json
import logging
import os
import socket
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Literal
from urllib.parse import urlsplit

import httpx
import simplejson
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError, constr

from .hl7 import END, LIMIT, START, TYPES, HeaderError, Message, MessageError, ack
from .transform import successful_transaction_response, transaction_bundle, transform, validate_bundle

load_dotenv()
logging.getLogger("httpx").setLevel(logging.WARNING)
ROOT = Path(__file__).resolve().parents[1]
DEMO_URL = "http://127.0.0.1:8000/api/demo"
DEMO_FAILURE = DEMO_URL + "/failure"
OUTBOUND_TIMEOUT = 3
MLLP_TIMEOUT = 30


class ClinicalJSONResponse(JSONResponse):
    def render(self, content):
        return simplejson.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def database(app):
    connection = sqlite3.connect(app.state.db, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def audit(db, message, event, detail=""):
    db.execute("INSERT INTO audit(message_id,time,event,detail) VALUES(?,?,?,?)",
               (message, now(), event, detail))


def initialise(app):
    with database(app) as db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS messages(
          id INTEGER PRIMARY KEY, received TEXT, transport TEXT, source TEXT, facility TEXT,
          control TEXT, version TEXT, kind TEXT, raw TEXT, parsed TEXT, bundle TEXT, error TEXT,
          status TEXT, duration REAL, duplicate_of INTEGER REFERENCES messages(id), ack TEXT
        );
        CREATE TABLE IF NOT EXISTS keys (
          source TEXT, facility TEXT, control TEXT, digest TEXT, message_id INTEGER REFERENCES messages(id),
          PRIMARY KEY(source,facility,control)
        );
        CREATE TABLE IF NOT EXISTS destinations(id INTEGER PRIMARY KEY,name TEXT,url TEXT,enabled INTEGER);
        CREATE TABLE IF NOT EXISTS deliveries(
          message_id INTEGER REFERENCES messages(id), destination_id INTEGER REFERENCES destinations(id),
          status TEXT, attempts INTEGER DEFAULT 0, http_status INTEGER, error TEXT, updated TEXT,
          PRIMARY KEY(message_id,destination_id)
        );
        CREATE TABLE IF NOT EXISTS audit(
          id INTEGER PRIMARY KEY,message_id INTEGER REFERENCES messages(id),time TEXT,event TEXT,detail TEXT
        );
        CREATE TABLE IF NOT EXISTS demo(key TEXT PRIMARY KEY, received TEXT, bundle TEXT);
        INSERT OR IGNORE INTO destinations(id,name,url,enabled)
        VALUES(1,'Local demonstration','http://127.0.0.1:8000/api/demo',0);
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(destinations)")}
        if "mode" not in columns:
            db.execute("ALTER TABLE destinations ADD COLUMN mode TEXT NOT NULL DEFAULT 'collection'")
        db.execute("UPDATE deliveries SET status='failed', error='Interrupted before delivery confirmation' WHERE status='sending'")


def resolve_destination(url):
    if url in (DEMO_URL, DEMO_FAILURE):
        return url.replace(":8000/", f":{int(os.getenv('FORGE_HTTP_PORT', '8000'))}/")
    allowed = {item.strip() for item in os.getenv("FORGE_ALLOWED_URLS", "").split(",") if item.strip()}
    parts = urlsplit(url)
    if (os.getenv("FORGE_EXTERNAL_DELIVERY") != "1" or url not in allowed
            or parts.scheme != "https" or not parts.hostname
            or parts.username is not None or parts.password is not None or parts.fragment):
        raise ValueError("Use the local demo or an explicitly allowed HTTPS destination")
    return url


async def delivery_address(target, local_demo):
    if local_demo:
        return target, {}, {}
    url = httpx.URL(target)
    host = url.raw_host.decode("ascii")
    addresses = await asyncio.get_running_loop().getaddrinfo(
        host, url.port or 443, type=socket.SOCK_STREAM
    )
    ips = [ipaddress.ip_address(result[4][0]) for result in addresses]
    def public_unicast(ip):
        if isinstance(ip, ipaddress.IPv6Address):
            if ip.sixtofour or ip.teredo:
                return False
            ip = ip.ipv4_mapped or ip
        return ip.is_global and not ip.is_multicast and not ip.is_reserved

    if not ips or not all(public_unicast(ip) for ip in ips):
        raise ValueError("Destination DNS must resolve only to public unicast addresses")
    # Connect to the checked IP while retaining the approved HTTP and TLS identity.
    return url.copy_with(host=str(ips[0])), {"Host": url.netloc.decode("ascii")}, {"sni_hostname": host}


async def route(app, message_id, retry=False, *, pending_only=False):
    with database(app) as db:
        message = db.execute("SELECT bundle FROM messages WHERE id=?", (message_id,)).fetchone()
        if not message or not message["bundle"]:
            return
        destinations = db.execute("""SELECT * FROM destinations d WHERE enabled=1 AND
            (NOT ? OR EXISTS (SELECT 1 FROM deliveries q WHERE q.message_id=?
                AND q.destination_id=d.id AND q.status='pending')) ORDER BY id""",
                                  (pending_only, message_id)).fetchall()
    if not destinations:
        return
    bundle = simplejson.loads(message["bundle"], use_decimal=True)
    key = "fhirforge-" + (bundle.get("id") or bundle["entry"][0]["resource"]["id"])
    async with httpx.AsyncClient(timeout=OUTBOUND_TIMEOUT, follow_redirects=False, trust_env=False,
                                 limits=httpx.Limits(max_keepalive_connections=0)) as client:
        for dest in destinations:
            with database(app) as db:
                claim = db.execute("""INSERT INTO deliveries(message_id,destination_id,status,updated)
                    SELECT ?,id,'sending',? FROM destinations WHERE id=? AND enabled=1
                    ON CONFLICT(message_id,destination_id) DO UPDATE SET status='sending',updated=excluded.updated
                    WHERE deliveries.status='pending' OR (deliveries.status='failed' AND ?)""",
                                   (message_id, now(), dest["id"], retry))
                if not claim.rowcount:
                    continue
                audit(db, message_id, "delivery_started", f"Destination {dest['id']}")
            status, error, http_status, attempts = "failed", None, None, 0
            try:
                target = resolve_destination(dest["url"])
                transaction = dest["mode"] == "transaction"
                payload = transaction_bundle(bundle) if transaction else bundle
                for _ in range(2):
                    attempts += 1
                    http_status = None
                    try:
                        async with asyncio.timeout(OUTBOUND_TIMEOUT):
                            address, host_headers, extensions = await delivery_address(
                                target, dest["url"] in (DEMO_URL, DEMO_FAILURE)
                            )
                            async with client.stream("POST", address, content=simplejson.dumps(payload).encode(),
                                                     extensions=extensions, headers={
                                "Content-Type": "application/fhir+json", "Accept": "application/fhir+json",
                                "Accept-Encoding": "identity", "Idempotency-Key": key, **host_headers
                            }) as response:
                                http_status = response.status_code
                                if transaction and 200 <= http_status < 300:
                                    body = bytearray()
                                    async for chunk in response.aiter_raw():
                                        if len(body) + len(chunk) > LIMIT * 8:
                                            break
                                        body.extend(chunk)
                                    else:
                                        try:
                                            parsed = json.loads(body)
                                        except (ValueError, RecursionError):
                                            parsed = None
                                        if successful_transaction_response(parsed, len(payload["entry"])):
                                            status, error = "delivered", None
                                            break
                                    error = "Invalid or unsuccessful FHIR transaction response"
                                    break
                        if 200 <= http_status < 300:
                            status, error = "delivered", None
                            break
                        error = f"Destination returned HTTP {http_status}"
                        if http_status < 500 and http_status not in (408, 429):
                            break
                    except (httpx.RequestError, OSError):
                        error = "Destination connection failed or timed out"
                    if attempts == 1:
                        await asyncio.sleep(0.15)
            except ValueError:
                error = "Destination URL or resolved address is disallowed"
            finally:
                with database(app) as db:
                    db.execute("""UPDATE deliveries SET status=?,attempts=attempts+?,http_status=?,error=?,updated=?
                                  WHERE message_id=? AND destination_id=?""",
                               (status, attempts, http_status, error or ("Interrupted" if status == "failed" else None),
                                now(), message_id, dest["id"]))
                    audit(db, message_id, status, f"Destination {dest['id']}")


async def ingest(app, raw, transport, *, defer_routing=False):
    start = perf_counter()
    message, tree, bundle, error = None, None, None, None
    header_rejected = False
    received = now()
    canonical = raw.replace("\r\n", "\r").replace("\n", "\r").strip("\r")
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    try:
        message = Message(raw)
        tree = message.tree()
        message.validate()
        bundle = transform(message)
    except ValidationError as exc:
        error = "FHIR validation failed at " + ", ".join(
            ".".join(map(str, issue["loc"])) for issue in exc.errors()[:6])
    except MessageError as exc:
        error = str(exc)
        header_rejected = isinstance(exc, HeaderError)
    rejected = message is None or header_rejected
    if message is None:
        try:
            message = Message(canonical.split("\r", 1)[0])
        except MessageError:
            pass
    status, code = ("failed", "AR" if rejected else "AE") if error else ("transformed", "AA")
    duplicate_of = None
    source, facility, control, version, kind = (
        (message.source, message.facility, message.control, message.version, message.kind)
        if message else ("", "", "", "", "")
    )
    with database(app) as db:
        db.execute("BEGIN IMMEDIATE")
        if source and control:
            original = db.execute("SELECT * FROM keys WHERE source=? AND facility=? AND control=?",
                                  (source, facility, control)).fetchone()
            if original:
                duplicate_of = original["message_id"]
                previous = db.execute("SELECT status,ack FROM messages WHERE id=?", (duplicate_of,)).fetchone()
                same = original["digest"] == digest
                error = None if same and previous["status"] == "transformed" else (
                    "Original message failed validation" if same else "Message control ID conflicts with different content")
                duplicate_code = "AA" if not error else "AE"
                if same and message.sep.join(("MSA", "AR", control)) in previous["ack"]:
                    duplicate_code = "AR"
                status, code, bundle = "duplicate", duplicate_code, None
        acknowledgment = ack(message, code)
        cursor = db.execute("""INSERT INTO messages(received,transport,source,facility,control,version,kind,raw,
                              parsed,bundle,error,status,duration,duplicate_of,ack) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (received, transport, source, facility, control, version, kind, raw,
                             json.dumps(tree) if tree is not None else None, simplejson.dumps(bundle) if bundle else None,
                             error, status, round((perf_counter() - start) * 1000, 2), duplicate_of, acknowledgment))
        message_id = cursor.lastrowid
        if source and control and not duplicate_of:
            db.execute("INSERT INTO keys VALUES(?,?,?,?,?)", (source, facility, control, digest, message_id))
        audit(db, message_id, "received", transport)
        audit(db, message_id, status)
        if bundle:
            db.execute("""INSERT INTO deliveries(message_id,destination_id,status,updated)
                          SELECT ?,id,'pending',? FROM destinations WHERE enabled=1""",
                       (message_id, now()))
    if bundle and not defer_routing:
        await route(app, message_id, pending_only=True)
    return get_message(app, message_id)


def get_message(app, message_id):
    with database(app) as db:
        row = db.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Message not found")
        result = dict(row)
        result["parsed"] = json.loads(result["parsed"]) if result["parsed"] else None
        result["bundle"] = simplejson.loads(result["bundle"], use_decimal=True) if result["bundle"] else None
        result["bundle_json"] = simplejson.dumps(result["bundle"], indent=2) if result["bundle"] else None
        result["deliveries"] = [dict(item) for item in db.execute(
            """SELECT deliveries.*,destinations.name FROM deliveries JOIN destinations
               ON destinations.id=destination_id WHERE message_id=?""", (message_id,))]
        result["history"] = [dict(item) for item in db.execute(
            "SELECT * FROM audit WHERE message_id=? ORDER BY id", (message_id,))]
        return result


async def mllp(app, reader, writer):
    try:
        while True:
            frame = await asyncio.wait_for(reader.readuntil(END), timeout=MLLP_TIMEOUT)
            if not frame.startswith(START) or len(frame) > LIMIT + 3 or START in frame[1:]:
                writer.write(START + ack(None, "AR").encode() + END)
                await writer.drain()
                break
            try:
                raw = frame[1:-2].decode("utf-8")
            except UnicodeDecodeError:
                writer.write(START + ack(None, "AR").encode() + END)
                await writer.drain()
                break
            result = await ingest(app, raw, "MLLP", defer_routing=True)
            writer.write(START + result["ack"].encode() + END)
            await writer.drain()
            if result["bundle"]:
                await route(app, result["id"], pending_only=True)
    except asyncio.LimitOverrunError:
        writer.write(START + ack(None, "AR").encode() + END)
        await writer.drain()
    except (asyncio.IncompleteReadError, TimeoutError, ConnectionError):
        pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except ConnectionError:
            pass


class Destination(BaseModel):
    name: constr(strip_whitespace=True, min_length=1, max_length=80)
    url: constr(strip_whitespace=True, min_length=1, max_length=500)
    enabled: bool = False
    mode: Literal["collection", "transaction"] = "collection"


class Toggle(BaseModel):
    enabled: bool


async def bounded(request, limit=LIMIT):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "Input exceeds size limit")
        body.extend(chunk)
    return bytes(body)


async def recover_pending(app):
    with database(app) as db:
        pending = db.execute("""SELECT DISTINCT q.message_id FROM deliveries q
            JOIN destinations d ON d.id=q.destination_id
            WHERE q.status='pending' AND d.enabled=1 ORDER BY q.message_id""").fetchall()
    for row in pending:
        await route(app, row["message_id"], pending_only=True)


def create_app(db_path=None, mllp_port=None):
    @asynccontextmanager
    async def lifespan(app):
        initialise(app)
        port = int(os.getenv("FORGE_MLLP_PORT", "2575")) if mllp_port is None else mllp_port
        connections = set()

        def connected(reader, writer):
            task = asyncio.create_task(mllp(app, reader, writer))
            connections.add(task)
            task.add_done_callback(connections.discard)

        server = await asyncio.start_server(connected, "127.0.0.1", port, limit=LIMIT + len(START))
        app.state.mllp_port = server.sockets[0].getsockname()[1]
        recovery = asyncio.create_task(recover_pending(app))
        try:
            yield
        finally:
            server.close()
            recovery.cancel()
            for task in connections:
                task.cancel()
            await asyncio.gather(recovery, *connections, return_exceptions=True)
            await server.wait_closed()

    app = FastAPI(title="FHIRForge", version="0.1.0", lifespan=lifespan)
    app.state.db = db_path if db_path is not None else os.getenv("FORGE_DB", "fhirforge.sqlite")
    app.add_middleware(CORSMiddleware,
                       allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=["Content-Type"])

    @app.middleware("http")
    async def local_origin(request, call_next):
        origin = request.headers.get("origin")
        port = os.getenv("FORGE_HTTP_PORT", "8000")
        allowed = {f"http://{host}:{p}" for host in ("localhost", "127.0.0.1") for p in (port, "5173")}
        if request.url.hostname not in {"localhost", "127.0.0.1", "testserver"}:
            return JSONResponse({"detail": "Invalid host"}, 400)
        if request.method in ("POST", "PATCH") and origin and origin not in allowed:
            return JSONResponse({"detail": "Invalid request origin"}, 403)
        if request.method in ("POST", "PATCH") and (
            request.url.path == "/api/destinations" or request.url.path.startswith("/api/destinations/")
        ):
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                return JSONResponse({"detail": "Expected application/json"}, 415)
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 4096:
                    return JSONResponse({"detail": "Input exceeds size limit"}, 413)
                body.extend(chunk)
            request._body = bytes(body)
        return await call_next(request)

    @app.post("/api/messages", openapi_extra={"requestBody":{"required":True,"content":{
        "text/plain":{"schema":{"type":"string"}}, "application/octet-stream":{"schema":{"type":"string","format":"binary"}}}}})
    async def receive(request: Request):
        content = request.headers.get("content-type", "").split(";")[0].lower()
        if content not in ("text/plain", "application/hl7-v2", "application/octet-stream"):
            raise HTTPException(415, "Submit UTF-8 HL7 text or a raw file body")
        try:
            raw = (await bounded(request)).decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(422, "Expected UTF-8 encoded HL7") from exc
        result = await ingest(app, raw, "File" if content == "application/octet-stream" else "HTTP")
        return ClinicalJSONResponse(result)

    @app.get("/api/messages")
    def messages(q: str = "", status: str = "", kind: str = "", limit: int = 100, offset: int = 0):
        with database(app) as db:
            rows = db.execute("""SELECT id,received,transport,source,control,kind,status,duration,error,
                (SELECT COUNT(*) FROM deliveries d WHERE d.message_id=m.id AND d.status='failed') delivery_failures
                FROM messages m WHERE
                (instr(lower(control),lower(?))>0 OR instr(lower(source),lower(?))>0 OR ?='')
                AND (?='' OR status=? OR (?='queue' AND (status='failed' OR EXISTS(
                SELECT 1 FROM deliveries d WHERE d.message_id=m.id AND d.status='failed'))))
                AND (?='' OR kind=?) ORDER BY id DESC LIMIT ? OFFSET ?""",
                (q,q,q,status,status,status,kind,kind,max(1,min(limit,100)),max(offset,0)))
            return [dict(row) for row in rows]

    @app.get("/api/messages/{message_id}")
    def detail(message_id: int):
        return ClinicalJSONResponse(get_message(app, message_id))

    @app.post("/api/messages/{message_id}/retry")
    async def reprocess(message_id: int):
        previous = get_message(app, message_id)
        if not previous["bundle"]:
            raise HTTPException(409, "Correct and resubmit invalid HL7 with a new MSH-10")
        await route(app, message_id, retry=True)
        return ClinicalJSONResponse(get_message(app, message_id))

    @app.get("/api/stats")
    def stats():
        with database(app) as db:
            statuses = dict(db.execute("SELECT status,COUNT(*) FROM messages GROUP BY status"))
            return {
                "received": sum(statuses.values()),
                **{name: statuses.get(name, 0) for name in ("transformed", "failed", "duplicate")},
                "delivered": db.execute("SELECT COUNT(DISTINCT message_id) FROM deliveries WHERE status='delivered'").fetchone()[0],
                "delivery_failures": db.execute("SELECT COUNT(*) FROM deliveries WHERE status='failed'").fetchone()[0],
                "pending": db.execute("""SELECT COUNT(*) FROM messages m WHERE bundle IS NOT NULL AND
                   (NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.message_id=m.id)
                    OR EXISTS (SELECT 1 FROM deliveries d WHERE d.message_id=m.id AND status IN ('pending','sending')))""").fetchone()[0],
                "average_ms": round(db.execute("SELECT COALESCE(AVG(duration),0) FROM messages").fetchone()[0], 2),
                "types": dict(db.execute("SELECT kind,COUNT(*) FROM messages WHERE kind<>'' GROUP BY kind"))
            }

    @app.get("/api/audit")
    def history():
        with database(app) as db:
            return [dict(row) for row in db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 200")]

    @app.get("/api/destinations")
    def destinations():
        with database(app) as db:
            return [dict(row) for row in db.execute("SELECT * FROM destinations ORDER BY id")]

    @app.post("/api/destinations", status_code=201)
    def create_destination(destination: Destination):
        if destination.mode == "transaction" and destination.url in (DEMO_URL, DEMO_FAILURE):
            raise HTTPException(422, "Use a FHIR server base URL for transaction delivery")
        try:
            resolve_destination(destination.url)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with database(app) as db:
            cursor = db.execute("INSERT INTO destinations(name,url,enabled,mode) VALUES(?,?,?,?)",
                                (destination.name, destination.url, destination.enabled, destination.mode))
            audit(db, None, "destination_created", f"Destination {cursor.lastrowid}")
            return {"id": cursor.lastrowid}

    @app.patch("/api/destinations/{destination_id}")
    def toggle(destination_id: int, value: Toggle):
        with database(app) as db:
            if not db.execute("UPDATE destinations SET enabled=? WHERE id=?",
                              (value.enabled,destination_id)).rowcount:
                raise HTTPException(404, "Destination not found")
            audit(db, None, "destination_toggled", f"Destination {destination_id}")
        return {"enabled": value.enabled}

    @app.post("/api/demo")
    async def demo(request: Request):
        body = await bounded(request, LIMIT * 8)
        key = request.headers.get("idempotency-key", "")
        if not key or len(key) > 100:
            raise HTTPException(422, "A bounded Idempotency-Key is required")
        try:
            incoming = simplejson.loads(body, use_decimal=True)
            validate_bundle(incoming)
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
            raise HTTPException(422, "Expected a valid FHIR collection Bundle") from exc
        with database(app) as db:
            cursor = db.execute("INSERT OR IGNORE INTO demo VALUES(?,?,?)", (key,now(),simplejson.dumps(incoming)))
            if not cursor.rowcount:
                previous = db.execute("SELECT bundle FROM demo WHERE key=?", (key,)).fetchone()
                if simplejson.loads(previous["bundle"], use_decimal=True) != incoming:
                    raise HTTPException(409, "Idempotency key already received with different content")
        return {"accepted": True}

    @app.get("/api/demo")
    def receipts():
        with database(app) as db:
            return [dict(row) for row in db.execute("SELECT key,received FROM demo ORDER BY received DESC LIMIT 100")]

    @app.post("/api/demo/failure")
    async def demo_failure(request: Request):
        await bounded(request, LIMIT * 8)
        raise HTTPException(503, "Synthetic destination failure")

    @app.get("/api/settings")
    def settings():
        return {"mllp_host": "127.0.0.1", "mllp_port": app.state.mllp_port, "limit_bytes": LIMIT,
                "external_delivery": os.getenv("FORGE_EXTERNAL_DELIVERY") == "1", "types": TYPES}

    @app.get("/api/samples/{kind}")
    def sample(kind: str, invalid: bool = False):
        if kind not in TYPES:
            raise HTTPException(404, "Unknown sample")
        from uuid import uuid4
        raw = (ROOT / "examples" / (kind.replace("^", "-") + ".hl7")).read_text(encoding="utf-8").replace("\n", "\r")
        raw = raw.replace("DEMO-CONTROL", uuid4().hex[:16])
        if invalid:
            raw = raw.replace("SYN-1042", "")
        return {"raw": raw}

    @app.get("/api/resources")
    def resources(q: str = "", limit: int = 100, offset: int = 0):
        with database(app) as db:
            return [dict(row) for row in db.execute("""
                SELECT m.id AS message_id,json_extract(e.value,'$.resource.resourceType') AS resource_type,
                    json_extract(e.value,'$.resource.id') AS id
                FROM messages m, json_each(m.bundle,'$.entry') e
                WHERE instr(lower(json_extract(e.value,'$.resource.resourceType')),lower(?))>0 OR ?=''
                ORDER BY m.id DESC LIMIT ? OFFSET ?
            """, (q,q,max(1,min(limit,100)),max(offset,0)))]

    dist = ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def frontend():
            return FileResponse(dist / "index.html")

    return app


app = create_app()
