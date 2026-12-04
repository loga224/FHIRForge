"""Export the five synthetic workflow fixtures and ORU transaction for the HL7 CLI."""
import argparse
import sys
from pathlib import Path

import simplejson

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from forge.hl7 import Message
from forge.transform import transaction_bundle, transform


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    target = parser.parse_args().output
    target.mkdir(parents=True, exist_ok=True)
    for source in sorted((ROOT / "examples").glob("*.hl7")):
        message = Message(source.read_text(encoding="utf-8"))
        message.validate()
        bundle = transform(message)
        (target / f"{source.stem}.json").write_text(simplejson.dumps(bundle, indent=2) + "\n", encoding="utf-8")
        if source.stem == "ORU-R01":
            (target / "ORU-R01-transaction.json").write_text(
                simplejson.dumps(transaction_bundle(bundle), indent=2) + "\n", encoding="utf-8"
            )


if __name__ == "__main__":
    main()
