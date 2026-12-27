#!/usr/bin/env python3
# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""문서의 접속 허용표와 access.yml이 같은지 확인한다. 다르면 배포를 멈춘다."""
import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent
doc = (ROOT.parent / "docs" / "02_접속허용표.md").read_text(encoding="utf-8")
data = yaml.safe_load((ROOT / "group_vars/all/access.yml").read_text(encoding="utf-8"))

from_doc = {}
for line in doc.splitlines():
    if re.match(r"\| N-\d+ \|", line):
        number, source, target, ports = [c.strip().replace("`", "") for c in line.strip("|").split("|")][:4]
        from_doc[number] = (
            {s.strip().lower() for s in source.split(",")},
            {s.strip().lower() for s in target.split(",")},
            {int(p) for p in ports.split(",")},
        )
from_code = {r["id"]: (set(r["from"]), set(r["to"]), set(r["ports"])) for r in data["access_rules"]}

problems = [f"{n}: 문서 {from_doc.get(n)} / 설정 {from_code.get(n)}"
            for n in sorted(from_doc.keys() | from_code.keys()) if from_doc.get(n) != from_code.get(n)]
if problems or not from_doc:
    print("접속 허용표와 access.yml이 다릅니다.", *problems, sep="\n", file=sys.stderr)
    sys.exit(1)
print(f"접속 허용표 {len(from_doc)}줄과 access.yml이 같습니다.")
