"""List what the newest Home Assistant wants for the parts these tests use.

    pip install pytest-homeassistant-custom-component
    pip install --upgrade homeassistant
    python tests_ha/newest.py > newest.txt
    pip install -r newest.txt

Each part of Home Assistant names its own packages in its manifest. This picks the ones in
requirements.txt and prints them at the versions the installed Home Assistant asks for.
"""
import json
import re
from pathlib import Path

import homeassistant


def name(line: str) -> str:
    return re.sub(r"[-_.]+", "-", re.split(r"[\[=<>~! ;]", line, maxsplit=1)[0]).lower()


ours = {name(line) for line in (Path(__file__).parent / "requirements.txt").read_text().splitlines()
        if line and not line.startswith("#")}
wanted = {}
for manifest in Path(homeassistant.__file__).parent.glob("components/*/manifest.json"):
    for line in json.loads(manifest.read_text()).get("requirements", []):
        if name(line) in ours:
            wanted[name(line)] = line
print("\n".join(wanted[key] for key in sorted(wanted)))
