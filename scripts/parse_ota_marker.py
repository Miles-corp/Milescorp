#!/usr/bin/env python3
"""Ecrit le marqueur MILES-OTA d'un corps de release dans GITHUB_OUTPUT."""

from __future__ import annotations

import json
import os
import re
import sys

MARKER_RE = re.compile(r"<!--\s*MILES-OTA\s+(\{.*?\})\s*-->", re.S)
FIELDS = ("mode", "version", "source_ref", "sha256", "asset")


def main() -> int:
    body = os.environ.get("OTA_BODY", "")
    data: dict[str, object] = {}
    match = MARKER_RE.search(body)
    if match:
        try:
            parsed = json.loads(match.group(1))
            if isinstance(parsed, dict):
                data = parsed
        except ValueError:
            data = {}
    mode = str(data.get("mode") or "iso")
    if mode not in ("iso", "app", "system"):
        mode = "iso"
    output = os.environ.get("GITHUB_OUTPUT")
    if not output:
        print("GITHUB_OUTPUT absent", file=sys.stderr)
        return 1
    with open(output, "a", encoding="utf-8") as handle:
        for field in FIELDS:
            value = str(data.get(field) or "").replace("\n", " ")
            if field == "mode":
                value = mode
            handle.write(f"{field}={value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
