#!/usr/bin/env python3
# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""장애 훈련. 장애를 내고, 알림을 기다리고, 원인을 확인하고, 되살린 시각을 잰다. ops에서 실행한다.

  python3 drill.py DR-01 [--round 1]
  python3 drill.py DR-08 --host          컨테이너를 지우거나 끄는 일은 PC의 drill.ps1이 맡는다
결과는 한 줄에 하나씩 /srv/ops/drills/results.jsonl에 바로 저장한다. 중간에 끊겨도 앞의 결과는 남는다.

- 알아차린 시각: 장애를 낸 뒤 해당 알림 메일이 메일함에 들어온 시각
- 되살린 시각: 점검용 페이지가 다시 "정상"을 보인 시각(DR-03, 04, 10은 그 장애의 지표가 정상으로 돌아온 시각)
복구는 정해 둔 명령을 바로 실행한다. 사람이 판단하는 시간은 들어 있지 않다.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, "/srv/repo/tests")
from common import connect, sh  # noqa: E402

RESULTS = "/srv/ops/drills/results.jsonl"
DEPLOY = "bash /srv/repo/ansible/deploy.sh"
PAGE = "curl -s --max-time 4 --cacert /etc/opslab/ca.crt -H 'Accept: text/plain' https://web/"


def mails(since):
    """since 뒤에 온 메일을 (시각, 상태, 알림 번호, 제목)으로 돌려준다."""
    data = json.load(urllib.request.urlopen("http://127.0.0.1:8025/api/v1/messages?limit=200", timeout=10))
    rows = []
    for m in data["messages"]:
        when = time.mktime(time.strptime(m["Created"][:19], "%Y-%m-%dT%H:%M:%S")) + float("0" + re.search(r"\.\d+|", m["Created"][19:]).group())
        found = re.match(r"\[(발생|해소)\] (A-\d+) .*\((\w+)\)", m["Subject"])
        if m["Created"].endswith("Z"):
            when -= time.timezone
        if found and when >= since:
            rows.append((when, found[1], found[2], found[3], m["Subject"]))
    return sorted(rows)


def wait(test, seconds, step=0.5):
    end = time.time() + seconds
    while time.time() < end:
        value = test()
        if value:
            return value
        time.sleep(step)
    return None


def page():
    return sh("ops", PAGE)[1].startswith("정상")


def quiet():
    """앞 훈련의 알림이 모두 풀려야 다음 훈련을 시작한다."""
    url = "http://127.0.0.1:9093/api/v2/alerts?active=true"
    if not page() or json.load(urllib.request.urlopen(url, timeout=10)):
        return False
    # 해소 메일까지 모두 와야 다음 훈련의 메일과 섞이지 않는다
    last = {(m[2], m[3]): m[1] for m in mails(0)}
    return all(state == "해소" for state in last.values())


def prom(text):
    from urllib.parse import urlencode
    url = "http://127.0.0.1:9090/api/v1/query?" + urlencode({"query": text})
    return json.load(urllib.request.urlopen(url, timeout=10))["data"]["result"]


def table():
    """(건수, 마지막 번호, 체크섬)"""
    out = sh("db", "mariadb -NBe 'SELECT COUNT(*), MAX(id) FROM opslab.checks; CHECKSUM TABLE opslab.checks'")[1]
    return out.replace("\n", " ").split()


# 장애마다: 내는 명령 → 볼 알림 → 원인을 찾는 명령 → 고치는 명령 → 정상인지 보는 방법
APP_INI = "sed -i 's/^\\[db\\]/[dbb]/' /etc/opslab/app.ini"
# 설정 파일에는 암호가 있어 비교 내용은 감춰진다. 어느 작업이 코드와 다른지만 본다
CHANGED = "{ grep -B1 -E '^changed:' || true; } | grep -oE 'TASK \\[[^]]+|^[-+][ A-Za-z].*'"
LEAK = r"""sed -i 's/^def record():/KEPT = []\n\n\ndef record():/; s/^    now = datetime.now()/    KEPT.append(bytearray(80_000_000))\n    now = datetime.now()/' /opt/opslab-app/app.py"""
FILL = r"""head -c 146800640 /dev/zero > /var/log/debug-app.log
nohup bash -c 'while head -c 262144 /dev/zero >> /var/log/debug-app.log; do sleep 0.5; done' >/dev/null 2>&1 &
echo $! > /run/opslab-fill.pid"""
# 인증 기관 키로 어제 끝난 인증서를 만들어 web에 넣는다. 원래 인증서 파일은 배포가 다시 만든다
EXPIRED = """set -e; t=$(mktemp -d /root/expired.XXXX); cd $t
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN=web -keyout k -out r 2>/dev/null
printf 'subjectAltName=DNS:web,DNS:localhost,IP:127.0.0.1\\n' > e
openssl x509 -req -in r -CA /srv/ops/pki/ca.crt -CAkey /srv/ops/pki/ca.key -extfile e -not_before $(date -u -d '-10 days' +%Y%m%d%H%M%SZ) -not_after $(date -u -d '-1 day' +%Y%m%d%H%M%SZ) -out c 2>/dev/null
S="ssh -i /srv/ops/ssh/deploy -o UserKnownHostsFile=/srv/ops/ssh/known_hosts deploy@web"
$S "sudo tee /etc/opslab/tls.crt >/dev/null" < c; $S "sudo tee /etc/opslab/tls.key >/dev/null" < k
$S sudo systemctl reload nginx; cd /; rm -r $t"""
DRILLS = {
    "DR-01": {"server": "app", "alert": "A-01", "fault": "pkill -9 -f /opt/opslab-app/app.py",
              "look": [("app", "journalctl -u opslab-app -n 6 --no-pager -o short-iso | cut -c1-160")], "fix": None},
    "DR-02": {"server": "app", "alert": "A-02", "fault": f"{APP_INI}; systemctl restart opslab-app",
              "look": [("app", "systemctl is-active opslab-app; journalctl -u opslab-app --since -3min --no-pager -o cat | grep -E 'Error|repeated|Failed' | sort | uniq -c | tail -4"),
                       ("ops", f"{DEPLOY} --tags app --check --diff 2>/dev/null | {CHANGED}")],
              "fix": ("ops", f"{DEPLOY} --tags app")},
    "DR-03": {"server": "web", "alert": "A-04", "fault": FILL,
              "look": [("web", "df -h /var/log | tail -1; du -ah /var/log | sort -rh | sed -n 2,4p; fuser -v /var/log/debug-app.log 2>&1 | tail -1; ps -eo pid,args | grep '[d]ebug-app' | head -2")],
              "fix": ("web", "kill $(cat /run/opslab-fill.pid); sleep 0.6; rm -f /var/log/debug-app.log /run/opslab-fill.pid"),
              "ok": lambda: float(sh("web", "df --output=pcent /var/log | tail -1 | tr -d ' %'")[1]) < 80},
    "DR-04": {"server": "web", "alert": "A-05",
              "fault_on": "ops", "fault": "opslab-cert issue web DNS:web,DNS:localhost,IP:127.0.0.1 13 && for e in crt key; do cat /srv/ops/pki/web.$e | ssh -i /srv/ops/ssh/deploy -o UserKnownHostsFile=/srv/ops/ssh/known_hosts deploy@web \"sudo tee /etc/opslab/tls.$e >/dev/null\"; done; ssh -i /srv/ops/ssh/deploy -o UserKnownHostsFile=/srv/ops/ssh/known_hosts deploy@web sudo systemctl reload nginx",
              "look": [("ops", "echo | openssl s_client -connect web:443 2>/dev/null | openssl x509 -noout -enddate; systemctl list-timers opslab-cert-renew.timer --no-pager | sed -n 2p; journalctl -u opslab-cert-renew -n 3 --no-pager -o cat")],
              "fix": ("ops", f"{DEPLOY} --tags tls"),
              "ok": lambda: sh("ops", "echo | openssl s_client -connect web:443 2>/dev/null | openssl x509 -noout -checkend 2592000")[0] == 0},
    "DR-05": {"server": "app", "alert": "A-06", "fault": f"{LEAK}; systemctl restart opslab-app",
              # 메모리가 차서 커널이 프로세스를 죽인 순간을 장애 시각으로 본다
              "begin": ("app", "n=$(sed -n 's/^oom_kill //p' /sys/fs/cgroup/memory.events); for i in $(seq 1200); do [ $(sed -n 's/^oom_kill //p' /sys/fs/cgroup/memory.events) -gt $n ] && { date +%s.%N; break; }; sleep 0.2; done"),
              "look": [("app", "journalctl -u opslab-app -n 40 --no-pager -o cat | grep -iE 'oom|kill|memory' | tail -4; systemctl show opslab-app -p MemoryMax,NRestarts,MemoryCurrent"),
                       ("ops", f"{DEPLOY} --tags app --check 2>/dev/null | {CHANGED}")],
              "fix": ("ops", f"{DEPLOY} --tags app"),
              "ok": lambda: sh("app", "! grep -q KEPT /opt/opslab-app/app.py && systemctl is-active -q opslab-app")[0] == 0 and page()},
    "DR-06": {"server": "db", "alert": "A-02", "fault": "sed -i '/port=\"3306\"/d' /etc/firewalld/zones/opslab.xml && firewall-cmd -q --reload; ss -K dport 1 >/dev/null 2>&1; true",
              "look": [("app", "journalctl -u opslab-app -n 1 --no-pager -o cat | cut -c1-200"), ("db", "systemctl is-active mariadb; ss -Htln sport = :3306 | awk '{print $4}'; firewall-cmd --zone=opslab --list-rich-rules | grep -c 3306"),
                       ("ops", f"{DEPLOY} --tags firewall --check --diff 2>/dev/null | grep -E '^[-+] +<'")],
              "fix": ("ops", f"{DEPLOY} --tags firewall")},
    "DR-07": {"server": "db", "alert": "A-02",
              "fault": "mariadb -NBe 'LOCK TABLES opslab.checks WRITE; SELECT COUNT(*), MAX(id) FROM opslab.checks; CHECKSUM TABLE opslab.checks; DROP TABLE opslab.checks'",
              "look": [("app", "journalctl -u opslab-app -n 1 --no-pager -o cat | cut -c1-200"), ("db", "mariadb -NBe 'show tables from opslab' | wc -l")],
              "fix": ("ops", "s='ssh -i /srv/ops/ssh/deploy -o UserKnownHostsFile=/srv/ops/ssh/known_hosts deploy@app sudo systemctl'; $s stop opslab-app; opslab-db-restore before-drop; c=$?; "
                             "echo \"CHECK $(ssh -i /srv/ops/ssh/deploy -o UserKnownHostsFile=/srv/ops/ssh/known_hosts deploy@db \"sudo mariadb -NBe 'SELECT COUNT(*), MAX(id) FROM opslab.checks; CHECKSUM TABLE opslab.checks'\" | xargs)\"; [ $c = 0 ] && $s start opslab-app; exit $c")},
    "DR-08": {"server": "db", "alert": "A-03", "host": True, "look": [("ops", "getent hosts db || echo 'db 주소를 찾을 수 없음'; timeout 3 bash -c '</dev/tcp/10.77.0.13/22' 2>&1 | tail -1 | cut -c1-120")]},
    "DR-09": {"server": "db", "alert": "A-07", "host": True, "look": [("db", "stat -c 'PID 1 시작 %y' /proc/1 | cut -c1-29; systemctl is-system-running; journalctl -u mariadb --no-pager -o cat | grep -iE 'recovery|ready for connections' | tail -3 | cut -c1-160")], "fix": None},
    "DR-10": {"server": "db", "alert": "A-09",
              # 예약을 끄고, 마지막 성공이 25시간 59분 전이 되도록 기록의 시각을 앞당겨 하루가 지난 상황을 만든다
              "fault": "systemctl disable -q --now opslab-backup-db-full.timer; f=/var/lib/opslab/textfile/job_backup-db-full.prom; t=$(( $(date +%s) - 26*3600 + 60 )); sed -i -E \"s/^(opslab_job_last_(success|run)_timestamp_seconds\\{[^}]*\\}) .*/\\1 $t/\" $f",
              "look": [("db", "systemctl is-enabled opslab-backup-db-full.timer; systemctl list-timers 'opslab-*' --all --no-pager | grep -c db-full; journalctl -u opslab-backup-db-full -n 2 --no-pager -o short-iso | cut -c1-120")],
              "fix": ("db", "systemctl enable -q --now opslab-backup-db-full.timer && systemctl start opslab-backup-db-full"),
              "ok": lambda: sh("db", "systemctl is-active -q opslab-backup-db-full.timer")[0] == 0 and not prom('time() - opslab_job_last_success_timestamp_seconds{task="backup-db-full"} > 3600')},
    # 요구사항의 10가지와 별도로 확인하는 것
    "E-01": {"server": "web", "alert": "A-02", "title": "이미 만료된 인증서",
             "fault_on": "ops", "fault": EXPIRED,
             "look": [("ops", f"{PAGE} -o /dev/null -S 2>&1 | head -1; echo | openssl s_client -connect web:443 2>/dev/null | openssl x509 -noout -enddate")],
             "fix": ("ops", f"{DEPLOY} --tags tls")},
    "E-03": {"server": "db", "alert": "A-08", "title": "백업 보관소가 꺼짐",
             "fault_on": "ops", "fault": "systemctl stop opslab-rest-server; ssh -i /srv/ops/ssh/deploy -o UserKnownHostsFile=/srv/ops/ssh/known_hosts deploy@db sudo systemctl start --no-block opslab-backup-etc",
             "look": [("db", "systemctl is-failed opslab-backup-etc; systemctl show opslab-backup-etc -p ExecMainStatus; journalctl -u opslab-backup-etc -n 20 --no-pager -o cat | grep -iE 'refused|retry' | tail -2 | cut -c1-200"), ("ops", "systemctl is-active opslab-rest-server")],
             "fix": ("ops", "systemctl start opslab-rest-server; ssh -i /srv/ops/ssh/deploy -o UserKnownHostsFile=/srv/ops/ssh/known_hosts deploy@db sudo systemctl start opslab-backup-etc"),
             "ok": lambda: sh("db", "! systemctl is-failed -q opslab-backup-etc")[0] == 0},
    "E-02": {"server": "db", "alert": "A-08", "title": "백업 보관소 주소가 틀려 백업이 거부됨",
             "fault": "sed -i 's#^\\(RESTIC_REPOSITORY=.*\\)/db/$#\\1/dbx/#' /etc/opslab/restic.env; systemctl start opslab-backup-etc; true",
             "look": [("db", "systemctl is-failed opslab-backup-etc; journalctl -u opslab-backup-etc -n 12 --no-pager -o cat | grep -iE 'refused|error|fatal|unable|40[13]' | tail -2 | cut -c1-200"),
                      ("ops", f"{DEPLOY} --tags backup --limit db --check 2>/dev/null | {CHANGED}")],
             "fix": ("ops", f"{DEPLOY} --tags backup --limit db; ssh -i /srv/ops/ssh/deploy -o UserKnownHostsFile=/srv/ops/ssh/known_hosts deploy@db sudo systemctl start opslab-backup-etc"),
             "ok": lambda: sh("db", "! systemctl is-failed -q opslab-backup-etc")[0] == 0},
}


def clock(t):
    return time.strftime("%H:%M:%S", time.localtime(t)) if t else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("drill", choices=DRILLS)
    parser.add_argument("--round", type=int, default=1)
    parser.add_argument("--host", action="store_true")
    args = parser.parse_args()
    d = DRILLS[args.drill]
    connect() if not args.host else None
    if not wait(quiet, 420, 3):
        sys.exit("앞 훈련의 알림이 풀리지 않아 시작하지 않습니다.")
    print(f"준비됨 {args.drill} {args.round}회", flush=True)
    row = {"drill": args.drill, "round": args.round, "date": time.strftime("%Y-%m-%d")}
    before = table()
    if d.get("host"):
        # PC가 장애를 내고 그 시각을 한 줄로 알려 준다
        start = float(sys.stdin.readline())
        fault = ""
    else:
        start = time.time()
        code, fault = sh(d.get("fault_on", d["server"]), d["fault"])
        if code:
            sys.exit(f"장애를 내지 못했습니다: {fault}")
    if d.get("begin"):
        out = sh(d["begin"][0], d["begin"][1], 400)[1]
        start = float(out.split()[-1])
    print(f"{clock(start)} 장애", flush=True)

    ok = d.get("ok", page)
    healed = None
    if d.get("fix", "") is None:
        # 저절로 되살아나야 하는 장애. 알림보다 먼저 살아날 수 있으므로 따로 잰다
        time.sleep(0.3)
        healed = time.time() if wait(ok, 400, 0.3) else None
    alert = wait(lambda: next((m for m in mails(start) if m[1] == "발생" and m[2] == d["alert"]), None), 420, 1)
    print(f"{clock(alert and alert[0])} 알림 {alert and alert[4]}", flush=True)
    found = [f"[{s}] {sh(s, c)[1]}" for s, c in d["look"]]
    row["cause"] = found
    looked = time.time()
    if d.get("fix"):
        code, out = sh(*d["fix"], 900)
        row["fix_code"], row["fix_output"] = code, out[-700:]
        healed = time.time() if wait(ok, 300, 0.5) else None
    elif args.drill == "DR-08":
        print("복구 시작", flush=True)
        # 페이지가 먼저 돌아오고, PC는 그 뒤로도 나머지 설정과 새 백업을 마저 한다
        healed = time.time() if wait(ok, 3600, 0.5) else None
        row["fix_output"] = sys.stdin.readline().strip()
    print(f"{clock(healed)} 되살림", flush=True)
    solved = wait(lambda: next((m for m in mails(start) if m[1] == "해소" and m[2] == d["alert"]), None), 600, 2)
    wait(quiet, 420, 3)
    time.sleep(3)
    every = mails(start)
    row.update({"start": clock(start), "detected": clock(alert and alert[0]), "looked": clock(looked), "healed": clock(healed), "resolved": clock(solved and solved[0]),
                "detect_s": round(alert[0] - start, 1) if alert else None, "heal_s": round(healed - start, 1) if healed else None,
                "before": before, "after": table(), "fault_output": fault[-300:],
                "mails": [f"{clock(m[0])} {m[4]}" for m in every]})
    os.makedirs(os.path.dirname(RESULTS), exist_ok=True)
    with open(RESULTS, "a", encoding="utf-8") as out:
        out.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(row, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
