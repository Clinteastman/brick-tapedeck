"""Makes the zip people unzip into their Ports folder:  python tools/package.py

Only files that git knows about go in, as they were last committed, so nothing of your own can.
"""

import hashlib
import io
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARTS = ["main.py", "tapedeck", "brick_ui", "art", "README.md", "LICENSE", "LICENSE-APACHE.txt", "NOTICE", "port"]
PLACES = {"port/Tape Deck.sh": "Tape Deck.sh", "port/uninstall": "tapedeck/uninstall"}
PICTURES = "https://raw.githubusercontent.com/Clinteastman/brick-tapedeck/main/docs"
WHEN = (2026, 1, 1, 0, 0, 0)  # the same files always make the same zip


def version(text):
    return text.split('__version__ = "')[1].split('"')[0]


def build(out, commit="HEAD"):
    made = subprocess.run(["git", "archive", "--format=tar", commit, "--", *PARTS], cwd=ROOT, capture_output=True, check=True)
    files = {}
    with tarfile.open(fileobj=io.BytesIO(made.stdout)) as tar:
        for member in tar:
            if member.isfile():
                files[PLACES.get(member.name, f"tapedeck/{member.name}")] = tar.extractfile(member).read()
    readme = files["tapedeck/README.md"].decode()
    files["tapedeck/README.md"] = readme.replace("](docs/", f"]({PICTURES}/").encode()  # they are not in the zip
    name = f"tape-deck-{version(files['tapedeck/tapedeck/__init__.py'].decode())}.zip"
    out.mkdir(exist_ok=True)
    with zipfile.ZipFile(out / name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(files):
            info = zipfile.ZipInfo(path, WHEN)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (0o755 if path in PLACES.values() else 0o644) << 16
            z.writestr(info, files[path])
    return out / name


if __name__ == "__main__":
    made = build(ROOT / "dist", *sys.argv[1:2])
    print(made, made.stat().st_size, hashlib.sha256(made.read_bytes()).hexdigest())
