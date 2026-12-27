#!/usr/bin/env python3
# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""일일 점검. 하루에 한 번 볼 것을 모아 '정상/확인 필요'로 보여 준다. 아무것도 바꾸지 않는다. lab.ps1 daily로 실행한다."""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from common import SERVERS, connect, sh

rows = []


def add(name, ok, text):
    rows.append((name, ok, text))


def ask(query):
    url = "http://127.0.0.1:9090/api/v1/query?" + urllib.parse.urlencode({"query": query})
    found = json.load(urllib.request.urlopen(url, timeout=10))["data"]["result"]
    return {" ".join(r["metric"].get(k, "") for k in (("target",) if "target" in r["metric"] else ("server", "task"))).strip(): float(r["value"][1]) for r in found}


def ages(tasks, limit_hours, name):
    found = ask(f'time() - opslab_job_last_success_timestamp_seconds{{task=~"{tasks}"}}')
    late = [k for k, v in found.items() if v > limit_hours * 3600]
    add(name, found and not late, ", ".join(f"{k} {v / 3600:.1f}시간 전" for k, v in sorted(found.items())) or "실행 기록 없음")


def main():
    connect()
    code, out = sh("ops", "curl -s --max-time 5 --cacert /etc/opslab/ca.crt -H 'Accept: text/plain' https://web/")
    add("점검용 페이지", out.startswith("정상"), out.replace("\n", " ")[:80] or "응답 없음")
    up = ask("up")
    count = json.load(urllib.request.urlopen("http://127.0.0.1:9090/api/v1/query?query=count(up==1)", timeout=10))["data"]["result"]
    count = int(float(count[0]["value"][1])) if count else 0
    add("지표 수집", bool(up) and count == 10, f"수집 대상 10개 중 {count}개 정상")
    alerts = json.load(urllib.request.urlopen("http://127.0.0.1:9093/api/v2/alerts?active=true", timeout=10))
    add("지금 울리는 알림", not alerts, ", ".join(f"{a['labels']['alertname']} {a['labels'].get('server', '')}" for a in alerts) or "없음")
    since = time.time() - 86400
    mails = json.load(urllib.request.urlopen("http://127.0.0.1:8025/api/v1/messages?limit=500", timeout=10))["messages"]
    recent = [m["Subject"] for m in mails if datetime.fromisoformat(m["Created"].replace("Z", "+00:00")).timestamp() > since and "[발생]" in m["Subject"]]
    add("지난 24시간 알림", True, f"{len(recent)}건" + (": " + ", ".join(sorted({re.search(r'A-\d+', s).group() for s in recent})) if recent else ""))

    disk = ask("max by (server) (1 - node_filesystem_avail_bytes / node_filesystem_size_bytes)")
    add("디스크", len(disk) == 4 and max(disk.values()) < 0.7, ", ".join(f"{k} {v:.0%}" for k, v in sorted(disk.items())))
    # 파일 캐시는 모자라면 바로 비워지므로 빼고, 프로그램과 커널이 붙잡은 것만 센다
    memory = {}
    for server in SERVERS:
        _, out = sh(server, "cd /sys/fs/cgroup; awk '/^(anon|kernel|shmem) / {n += $2} END {print n}' memory.stat; cat memory.max")
        used, limit = map(int, out.split())
        memory[server] = used / limit
    add("메모리", len(memory) == 4 and max(memory.values()) < 0.9, ", ".join(f"{k} {v:.0%}" for k, v in sorted(memory.items())))
    ages("backup-etc|backup-db-full", 26, "매일 백업")
    ages("backup-db-binlog", 1.25, "변경 기록 백업")
    ages("restore-verify", 8 * 24, "주간 복원 확인")
    days = ask("(min by (server) (probe_ssl_earliest_cert_expiry) - time()) / 86400")
    left = min(days.values(), default=0)
    add("웹 인증서", left > 30, f"{left:.0f}일 남음")
    drift = ask("opslab_drift_items")
    add("코드와 다른 설정", len(drift) == 4 and not any(drift.values()), ", ".join(f"{k} {v:.0f}개" for k, v in sorted(drift.items())) or "비교 기록 없음")

    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    today = datetime.now().strftime("%Y-%m-%d")
    for server in SERVERS:
        _, failed = sh(server, "systemctl --failed --no-legend --plain | awk '{print $1}' | xargs")
        add(f"{server} 실패한 서비스", not failed, failed or "없음")
        code, updates = sh(server, "dnf -q updateinfo list --security --updates | grep -c . || true", 180)
        add(f"{server} 보안 업데이트", updates == "0", f"{updates}건 남음")
        _, log = sh("ops", f"cat /srv/ops/logs/access/{server}/{{{yesterday},{today}}}.log 2>/dev/null | "
                           "awk '/Invalid user|Failed (password|publickey)|Connection closed by authenticating/ {f++} / sudo.*COMMAND=/ && !/ deploy : / {s++} END {print f+0, s+0}'")
        refused, used = (log.split() + ["?", "?"])[:2]
        add(f"{server} 접속 기록", refused.isdigit() and int(refused) < 20, f"어제와 오늘 SSH 거부 {refused}번, 사람의 sudo {used}번")

    print(f"일일 점검 {datetime.now():%Y-%m-%d %H:%M}")
    for name, ok, text in rows:
        print(f"{'정상     ' if ok else '확인 필요'} {name}: {text}")
    bad = sum(1 for r in rows if not r[1])
    print(f"\n확인 필요 {bad}개 / 전체 {len(rows)}개")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
