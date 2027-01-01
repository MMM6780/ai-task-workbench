"""Check the contents of a workbench skill ZIP without installing or running it."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import zipfile


def check(path):
    with zipfile.ZipFile(path) as archive:
        files = archive.infolist()
        names = {member.filename for member in files}
        if len({name.casefold() for name in names}) != len(files):
            raise ValueError("Duplicate archive entry")
        for member in files:
            name = member.filename
            p = PurePosixPath(name)
            if (not name or p.is_absolute() or str(p) != name or ".." in p.parts
                    or "\\" in name or ":" in name or member.external_attr >> 28 == 10):
                raise ValueError("Unsafe path: " + name)
        lines = archive.read("CONTENTS.sha256").decode("utf-8").splitlines()
        expected = {}
        for line in lines:
            checksum, name = line.split("  ", 1)
            if name in expected:
                raise ValueError("Duplicate checksum: " + name)
            expected[name] = checksum
        if names - {"CONTENTS.sha256"} != set(expected):
            raise ValueError("Inventory mismatch")
        for name, checksum in expected.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != checksum:
                raise ValueError("Changed file: " + name)
        core = {name.split("/")[0] for name in names if name.count("/") == 1 and name.endswith("/SKILL.md")}
        extra = {name for name in names if name.startswith("optional/") and name.endswith("/SKILL.md")}
        if core != {"product-selector", "xianyu-scout", "shopping-cart", "skill-platform-builder",
                    "skill-review", "chat-ime", "precise-prompt"}:
            raise ValueError("Missing or unexpected default skill")
        print(f"{path.name}: OK | {len(core)} core + {len(extra)} optional | {len(expected)} checked files")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archives", type=Path, nargs="+")
    for item in ap.parse_args().archives:
        check(item)
