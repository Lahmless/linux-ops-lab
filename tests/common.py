# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""시험이 함께 쓰는 기능. ops에서 root로 실행하며, 다른 서버에는 배포용 계정으로 들어간다."""
import json
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

SERVERS = {"ops": "10.77.0.10", "web": "10.77.0.11", "app": "10.77.0.12", "db": "10.77.0.13"}
SSH = ["ssh", "-i", "/srv/ops/ssh/deploy", "-o", "UserKnownHostsFile=/srv/ops/ssh/known_hosts", "-o", "BatchMode=yes",
       "-o", "ConnectTimeout=10", "-o", "ControlMaster=auto", "-o", "ControlPath=/run/opslab-test-%h",
       "-o", "ControlPersist=60", "-o", "LogLevel=ERROR"]
results = []
_lock = threading.Lock()


def sh(server, script, timeout=120):
    """서버에서 root로 스크립트를 실행하고 (종료 코드, 출력)을 돌려준다."""
    command = ["bash", "-s"] if server == "ops" else SSH + [f"deploy@{SERVERS[server]}", "sudo bash -s"]
    script = "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin LC_ALL=C.UTF-8\n" + script
    try:
        done = subprocess.run(command, input=script, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              encoding="utf-8", errors="replace", timeout=timeout)
        return done.returncode, done.stdout.strip()
    except subprocess.TimeoutExpired as error:
        return 124, f"{timeout}초 초과: {error.stdout or ''}"


def connect():
    """SSH 연결을 미리 하나씩 연다. 한꺼번에 처음 열면 안내문이 시험 출력에 섞인다."""
    for server in SERVERS:
        code, out = sh(server, "true", 30)
        if code or out:
            sys.exit(f"{server}에 접속하지 못했습니다: {out}")


def record(number, server, title, passed, detail=""):
    row = {"id": number, "server": server, "title": title, "pass": bool(passed), "detail": str(detail).strip()[:600]}
    with _lock:
        results.append(row)
    return row["pass"]


def together(jobs, workers=8):
    """서로 상관없는 시험을 함께 실행한다. 시험 자체가 죽으면 실패로 남긴다."""
    def guard(job):
        function, *args = job
        try:
            function(*args)
        except Exception as error:  # 시험이 멈추지 않고 실패로 기록되게 한다
            record("오류", "-", f"{function.__name__}{args}", False, repr(error))
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(guard, jobs))


def finish(path=None, started=None):
    order = sorted(results, key=lambda r: (r["id"], r["server"]))
    failed = [r for r in order if not r["pass"]]
    for r in failed:
        print(f"실패 {r['id']} {r['server']} {r['title']}\n     {r['detail']}")
    seconds = f", {time.time() - started:.0f}초" if started else ""
    print(f"통과 {len(order) - len(failed)} / 전체 {len(order)}, 실패 {len(failed)}{seconds}")
    if path:
        with open(path, "w", encoding="utf-8") as out:
            out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in order)
    sys.exit(1 if failed or not order else 0)


def allowed_access():
    """docs/02_접속허용표.md의 표를 읽어 (출발, 도착, 포트) 집합으로 만든다."""
    allowed = set()
    text = open("/srv/repo/docs/02_접속허용표.md", encoding="utf-8").read()
    for line in text.splitlines():
        if re.match(r"\| N-\d+ \|", line):
            source, target, ports = [c.replace("`", "") for c in line.strip("|").split("|")][1:4]
            allowed |= {(s.strip().lower(), t.strip(), int(p)) for s in source.split(",")
                        for t in target.split(",") for p in ports.split(",")}
    assert len(allowed) >= 12, "허용표를 읽지 못했습니다"
    return allowed
