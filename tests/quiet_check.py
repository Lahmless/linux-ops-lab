#!/usr/bin/env python3
# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""FR-18: 아무 일도 없는 6시간 동안 알림이 0건인지, 저장된 지표와 메일로 확인한다.

  python3 quiet_check.py "2026-12-28 05:00" [--hours 6] [--out 파일]
지켜보는 프로그램을 6시간 켜 두지 않고 끝난 뒤에 기록을 읽는다. PC가 잠들거나 서버가 꺼져 지표가 빈 구간이 있으면 실패다.
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime

from common import finish, record


def ask(query, at):
    url = "http://127.0.0.1:9090/api/v1/query?" + urllib.parse.urlencode({"query": query, "time": at})
    return json.load(urllib.request.urlopen(url, timeout=30))["data"]["result"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("start")
    parser.add_argument("--hours", type=float, default=6)
    parser.add_argument("--out")
    args = parser.parse_args()
    start = datetime.strptime(args.start, "%Y-%m-%d %H:%M").timestamp()
    end, span = start + args.hours * 3600, int(args.hours * 3600)
    if end > time.time():
        sys.exit(f"아직 끝나지 않았습니다. {datetime.fromtimestamp(end):%H:%M} 뒤에 다시 실행하세요.")
    period = f"{args.start}부터 {args.hours:g}시간"

    # 15초마다 하나씩 쌓여야 한다. 빈 구간이 있으면 알림이 없었던 것이 아니라 보지 못한 것이다
    for row in ask(f"count_over_time(up[{span}s])", end):
        name, count = f"{row['metric'].get('job')} {row['metric'].get('instance')}", int(row["value"][1])
        record("FR-18", row["metric"].get("server", "-"), f"{name} 지표에 빈 구간이 없음", count >= span / 15 * 0.99, f"{count}개 / {span // 15}개")
    good = ask(f'min_over_time(probe_success{{job="page"}}[{span}s])', end)
    record("FR-18", "web", "점검용 페이지가 내내 정상", good and all(r["value"][1] == "1" for r in good), good)
    fired = ask(f"count_over_time(ALERTS[{span}s])", end)
    record("FR-18", "ops", f"{period} 동안 조건에 걸린 알림 없음", not fired, [(r["metric"].get("alertname"), r["metric"].get("alertstate"), r["value"][1]) for r in fired])
    mails = json.load(urllib.request.urlopen("http://127.0.0.1:8025/api/v1/messages?limit=1000", timeout=10))["messages"]
    came = [m["Subject"] for m in mails if start <= datetime.fromisoformat(m["Created"].replace("Z", "+00:00")).timestamp() <= end]
    record("FR-18", "ops", f"{period} 동안 알림 메일 0건", not came, came)
    finish(args.out)


if __name__ == "__main__":
    main()
