"""Build from a clean Git export, under Debian 13 with python3-packaging."""
import argparse
from email.parser import BytesParser
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import platform
import re
import sys
import tarfile
import zipfile

from packaging.tags import sys_tags, parse_tag
from packaging.utils import canonicalize_name, parse_wheel_filename

HERE = Path(__file__).resolve().parent
API = HERE.parents[1] / "MILES_API"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def digest(data):
    return sha256(data).hexdigest()


def lock(directory):
    require(sys.version_info[:3] == (3, 13, 5) and platform.machine() == "x86_64"
            and platform.python_implementation() == "CPython"
            and Path("/etc/debian_version").read_text().startswith("13"), "Wrong build platform")
    direct = dict(line.split("==") for line in (API / "requirements.txt").read_text().splitlines()
                  if line and not line.startswith("#"))
    supported = set(sys_tags())
    entries = {}
    for path in sorted(directory.iterdir()):
        require(path.is_file() and not path.is_symlink() and path.suffix == ".whl", "Wheel files only")
        name, version, _, tags = parse_wheel_filename(path.name)
        require(name not in entries and any(
            str(tag) == "py3-none-any" or
            (tag.abi in {"cp313", "abi3"} and tag.platform.endswith("_x86_64"))
            for tag in tags & supported), "Duplicate or incompatible wheel")
        with zipfile.ZipFile(path) as archive:
            def metadata(filename):
                member, = [p for p in archive.namelist() if p.endswith(".dist-info/" + filename)]
                return BytesParser().parsebytes(archive.read(member))
            info = metadata("METADATA")
            declared = set().union(*(parse_tag(t) for t in metadata("WHEEL").get_all("Tag")))
            require(declared & tags & supported and canonicalize_name(info["Name"]) == name
                    and info["Version"] == str(version) and archive.testzip() is None, "Invalid metadata")
        require(name not in direct or direct[name] == str(version), "Wrong direct version")
        entries[name] = f"{name}=={version} --hash=sha256:{digest(path.read_bytes())}"
    require(direct.keys() <= entries.keys(), "Missing dependency")
    lines = ["# Debian 13 amd64 / CPython 3.13.5"]
    for title, names in (("Direct", direct), ("Transitive", entries.keys() - direct.keys())):
        lines.extend(["# " + title, *(entries[n] for n in sorted(names))])
    return "\n".join(lines) + "\n"


def build(args, locked):
    require(re.fullmatch("[0-9a-f]{40}", args.source), "Expected full source SHA")
    require((HERE / "requirements.lock").read_bytes() == locked.encode(), "Wheel lock mismatch")
    files = {"requirements.lock": locked.encode()}
    for path in (API / "app").rglob("*.py"):
        require(not path.is_symlink(), "Unexpected link")
        files[path.relative_to(API).as_posix()] = path.read_bytes()
    require("app/production.py" in files, "Missing entry point")
    for path in args.wheels.iterdir():
        files["wheels/" + path.name] = path.read_bytes()
    for name in ("config/private.env.example", "README.md"):
        files[name] = (HERE / name).read_bytes()
    files["systemd/miles-api-m048.service"] = (HERE / "miles-api-m048.service.in").read_bytes()
    manifest = dict(repository="Miles-corp/Milescorp", branch="Miles-API", source=args.source,
                    api="0.2.0", package="M048.2-A", target="Debian 13 x86_64",
                    python="CPython 3.13.5", sqlite_schema=3, systemd=257,
                    limits="Offline container only. No physical slots, network provisioning or production test.",
                    lock_sha256=digest(files["requirements.lock"]),
                    dependencies=[line.split()[0] for line in locked.splitlines() if not line.startswith("#")])
    files["MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    files["SHA256SUMS"] = "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()
    with args.output.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as archive:
            for name, data in sorted(files.items()):
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                entry.mode = 0o644
                archive.addfile(entry, io.BytesIO(data))
    for name in ("requirements.lock", "MANIFEST.json", "SHA256SUMS"):
        print(name, digest(files[name]))
    print(len(files), args.output.stat().st_size, digest(args.output.read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheels", type=Path)
    parser.add_argument("--source")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    locked = lock(args.wheels)
    if args.output and args.source:
        build(args, locked)
    elif not args.output and not args.source:
        print(locked, end="")
    else:
        parser.error("Provide both --source and --output for a build")
