#!/usr/bin/env python3
# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""FR-19 시험. 네 서버의 패키지 두 개를 옛 버전으로 내려 밀린 보안 업데이트를 만들고, 업데이트가 순서대로 되는지와
도중에 실패하면 멈추는지 확인한다. ops에서 실행한다. 끝나면 네 서버 모두 최신 버전으로 돌아온다."""
import argparse
import os
import re
import subprocess
import threading
import time

from common import SERVERS, connect, finish, record, sh, together

ORDER = ["app", "web", "db", "ops"]
PACKAGES = "expat openssl-libs openssl"
UPDATE = ["flock", "-w", "900", "/run/opslab-deploy.lock", "ansible-playbook", "/srv/repo/ansible/update.yml"]
PAGE = "curl -s --max-time 2 --cacert /etc/opslab/ca.crt -H 'Accept: text/plain' https://web/"


def versions(server):
    return sh(server, "rpm -q expat openssl-libs | xargs")[1]


def downgrade(server):
    # 내린 라이브러리를 실제로 쓰고 있어야 '다시 시작할 서비스'를 찾는지 볼 수 있다
    main = {"app": "opslab-app", "web": "nginx", "db": "mariadb", "ops": "grafana-server"}[server]
    code, out = sh(server, f"dnf -y -q downgrade {PACKAGES} && systemctl restart {main} rsyslog", 300)
    if code:
        raise RuntimeError(out[-300:])


def update():
    env = dict(os.environ, ANSIBLE_CONFIG="/srv/repo/ansible/ansible.cfg", LC_ALL="C.UTF-8")
    done = subprocess.run(UPDATE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
    return done.returncode, done.stdout


def watch(stop, gaps):
    """0.5초마다 페이지를 열어 멈춘 구간을 잰다."""
    down = None
    while not stop.is_set():
        fine = sh("ops", PAGE)[1].startswith("정상")
        now = time.time()
        if not fine and down is None:
            down = now
        if fine and down is not None:
            gaps.append(round(now - down, 1))
            down = None
        time.sleep(0.5)
    if down is not None:
        gaps.append(None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out")
    args = parser.parse_args()
    started = time.time()
    connect()
    latest = {s: versions(s) for s in SERVERS}

    # 1. 끝까지 성공하는 경우
    together([(downgrade, s) for s in SERVERS], 4)
    old = {s: versions(s) for s in SERVERS}
    record("FR-19", "-", "시험 준비: 네 서버 모두 옛 버전으로 내려감", all(old[s] != latest[s] for s in SERVERS), old)
    stop, gaps = threading.Event(), []
    watcher = threading.Thread(target=watch, args=(stop, gaps))
    watcher.start()
    begin = time.time()
    code, out = update()
    took = time.time() - begin
    stop.set()
    watcher.join()
    done = re.findall(r'"msg": "(\w+): (업데이트 .*)"', out)
    record("FR-19", "-", "app, web, db, ops 순서로 한 대씩", code == 0 and [d[0] for d in done] == ORDER, f"{took:.0f}초 {done}" if done else out[-500:])
    record("FR-19", "-", "업데이트하는 동안 페이지가 멈춘 시간(초)", None not in gaps, f"{len(gaps)}번 {gaps}")
    for s in SERVERS:
        record("FR-19", s, "최신 버전으로 올라감", versions(s) == latest[s], versions(s))
        # 사람이나 시험이 연 접속은 빼고 서비스와 systemd 자신(PID 1)만 본다
        _, left = sh(s, "for m in $(grep -lE ' /usr/.*(ssl|crypto|expat).*\\(deleted\\)$' /proc/[0-9]*/maps 2>/dev/null); do p=${m%/maps}; "
                        "{ [ $p = /proc/1 ] || grep -q system.slice $p/cgroup; } && cat $p/comm; done | sort | uniq -c | xargs")
        record("FR-19", s, "옛 라이브러리를 쓰는 서비스가 없음", left == "", left)

    # 2. web에서 실패하는 경우. nginx 설정을 망가뜨려 두면 켜져 있는 동안은 멀쩡하다가 다시 시작할 때 실패한다
    together([(downgrade, s) for s in SERVERS], 4)
    try:
        sh("web", "cp -a /etc/nginx/nginx.conf /run/keep.conf; echo 'broken' >> /etc/nginx/nginx.conf")
        code, out = update()
        now = {s: versions(s) for s in SERVERS}
        record("FR-19", "web", "web에서 실패하면 명령이 실패로 끝남", code != 0 and "failed=1" in out, f"종료 코드 {code}")
        record("FR-19", "-", "app은 끝났고 db와 ops는 건드리지 않음", now["app"] == latest["app"] and now["db"] == old["db"] and now["ops"] == old["ops"], now)
    finally:
        sh("web", "cp -a /run/keep.conf /etc/nginx/nginx.conf; rm /run/keep.conf; systemctl reset-failed nginx; systemctl restart nginx")
    code, out = update()
    record("FR-19", "-", "고친 뒤 다시 실행하면 남은 서버까지 끝남", code == 0 and all(versions(s) == latest[s] for s in SERVERS), f"종료 코드 {code}")
    finish(args.out, started)


if __name__ == "__main__":
    main()
