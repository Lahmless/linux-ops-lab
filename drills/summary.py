#!/usr/bin/env python3
# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""훈련 결과(results.jsonl)를 장애 보고서의 표로 정리한다. 목표를 못 지킨 것은 '못 지킴'으로 적는다."""
import json
import re
import statistics
import sys
from collections import Counter

# 알아차리는 목표, 되살리는 목표(초). 요구사항 정의서 5장의 값
GOAL = {"DR-01": (60, 60), "DR-02": (120, 600), "DR-03": (None, 600), "DR-04": (None, 600), "DR-05": (120, 600),
        "DR-06": (120, 600), "DR-07": (300, 1800), "DR-08": (120, 3600), "DR-09": (120, 300), "DR-10": (None, 3600)}


def show(seconds):
    if seconds is None:
        return "안 됨"
    return f"{seconds:.0f}초" if seconds < 100 else f"{int(seconds // 60)}분 {seconds % 60:.0f}초"


def judge(values, goal):
    middle = statistics.median(v if v is not None else float("inf") for v in values)
    return middle, "" if goal is None else ("지킴" if middle <= goal else "못 지킴")


def lost(row):
    """잃은 데이터. 시간만 보면 옛 데이터로 되살아난 것을 놓친다."""
    if row["drill"] == "DR-08":
        last = re.findall(r"\d{4}-\d\d-\d\d (\d\d):(\d\d):(\d\d)", row["fix_output"])[-1]
        sec = lambda t: int(t[0]) * 3600 + int(t[1]) * 60 + int(t[2])
        return f", 마지막 {show((sec(row['start'].split(':')) - sec(last)) % 86400)} 치를 잃음"
    if row["drill"] == "DR-07":
        check = re.search(r"CHECK (\d+) \d+ \S+ (\d+)", row["fix_output"])
        whole = row["fault_output"].split()
        if check and (check[1], check[2]) != (whole[0], whole[3]):
            return f", **{int(whole[0]) - int(check[1])}건을 잃음**"
        return ", 지우기 직전과 체크섬까지 같음" if check else ""
    return "" if int(row["after"][0]) >= int(row["before"][0]) else ", **기록이 줄어듦**"


def main():
    rows = {}
    with open(sys.argv[1] if len(sys.argv) > 1 else "drills/results.jsonl", encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            rows[row["drill"], row["round"]] = row  # 다시 한 회차는 마지막 것을 쓴다
    print("| 번호 | 알림까지 1·2·3회 | 대표 | 시간 목표 | 되살리기까지 1·2·3회 | 대표 | 시간 목표 |\n| --- | --- | --- | --- | --- | --- | --- |")
    for drill, (detect, heal) in GOAL.items():
        found = [rows[k] for k in sorted(rows) if k[0] == drill and k[1] <= 3]  # 4회차부터는 고친 뒤 확인한 것
        if not found:
            continue
        cells = [drill]
        for key, goal in (("detect_s", detect), ("heal_s", heal)):
            values = [r[key] for r in found]
            middle, verdict = judge(values, goal)
            cells += [", ".join(map(show, values)), show(middle), f"{show(goal)} {verdict}" if goal else "별도"]
        print("| " + " | ".join(cells) + " |")
    print("\n| 번호 | 회 | 발생·해소 메일 | 기록 수(전 → 후) |\n| --- | --- | --- | --- |")
    for (drill, number), row in sorted(rows.items()):
        kinds = Counter(re.sub(r"^\S+ \[(..)\] (A-\d+) .*\((\w+)\)$", r"\2 \3 \1", m) for m in row["mails"])
        odd = "" if all(v == 1 for v in kinds.values()) else " ← 한 번씩이 아님"
        print(f"| {drill} | {number} | {', '.join(f'{k} {v}' for k, v in sorted(kinds.items()))}{odd} | {row['before'][0]} → {row['after'][0]}{lost(row)} |")


if __name__ == "__main__":
    main()
