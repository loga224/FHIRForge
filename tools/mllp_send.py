"""Send a synthetic HL7 file over MLLP and print the returned ACK."""
import argparse
import socket
from pathlib import Path
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--port", type=int, default=2575)
    parser.add_argument("--fresh-control", action="store_true", help="Replace the sample control ID")
    args = parser.parse_args()
    raw = args.file.read_text(encoding="utf-8-sig").strip("\n").replace("\n", "\r") + "\r"
    if args.fresh_control:
        raw = raw.replace("DEMO-CONTROL", uuid4().hex[:16])
    with socket.create_connection(("127.0.0.1", args.port), timeout=20) as connection:
        connection.sendall(b"\x0b" + raw.encode() + b"\x1c\r")
        with connection.makefile("rb") as stream:
            start = stream.read(1)
            response = bytearray()
            while not response.endswith(b"\x1c\r"):
                byte = stream.read(1)
                if not byte or len(response) > 262144:
                    raise SystemExit("Incomplete or oversized MLLP ACK")
                response.extend(byte)
    if start != b"\x0b":
        raise SystemExit("Invalid MLLP start byte")
    print(response[:-2].decode().replace("\r", "\n"))


if __name__ == "__main__":
    main()
