#!/usr/bin/env python3
# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""시험의 검출력. 설정을 한 곳씩 일부러 망가뜨리고, 정한 시험이 실패하는지 확인한 뒤 되돌린다. ops에서 실행한다.

  python3 detect_test.py [--only 정규식] [--out 결과 파일]
"""
import argparse
import json
import os
import re
import subprocess
import time

from common import SERVERS, connect, finish, record, sh, together

RELOAD_SSH = "systemctl reload sshd"


def edit(path, change, after="true"):
    """파일을 고치는 명령과 되돌리는 명령의 쌍. 원래 파일은 같은 폴더가 아닌 /run에 둔다."""
    keep = "/run/opslab-keep-" + path.replace("/", "_")
    return (f"cp -a {path} {keep} && sed -i {change} {path} && ! cmp -s {path} {keep} && {after}",
            f"cp -a {keep} {path} && rm {keep}; {after}")


UNIT = "systemctl daemon-reload; systemctl restart"
RULE = 'rule family="ipv4" source address="10.77.0.12" port port="3306" protocol="tcp" accept'
# Rocky 10의 OpenSSL은 SHA-1 서명을 막아서 ssl_protocols만 바꿔서는 TLS 1.1이 열리지 않는다.
# 시험이 정말 잡는지 보려고, OS 정책을 끄고 서명이 필요 없는 RSA 키 교환으로 실제로 연다
TLS11 = """cp -a /etc/nginx/nginx.conf /run/opslab-nginx.conf
openssl req -x509 -newkey rsa:2048 -nodes -subj /CN=web -days 2 -keyout /run/opslab-rsa.key -out /run/opslab-rsa.crt 2>/dev/null
sed -i 's/ssl_protocols .*/ssl_ciphers AES128-SHA:@SECLEVEL=0; ssl_protocols TLSv1.1 TLSv1.2;/; s#/etc/opslab/tls\\.#/run/opslab-rsa.#' /etc/nginx/nginx.conf
printf '[Service]\\nEnvironment=OPENSSL_CONF=/dev/null\\n' > /etc/systemd/system/nginx.service.d/zz-break.conf
systemctl daemon-reload; systemctl restart nginx; sleep 1"""
# 번호, 서버, 망가뜨리는 것, 돌릴 시험, 실패해야 하는 시험, 망가뜨리는 명령, 되돌리는 명령
BREAKS = [
    ("D-01", "web", "서비스를 끔", "구성", "C-01", "systemctl disable --now node_exporter", "systemctl enable --now node_exporter"),
    ("D-02", "web", "인증서 개인 키를 누구나 읽음", "구성", "C-04", "chmod 644 /etc/opslab/tls.key", "chmod 640 /etc/opslab/tls.key"),
    ("D-03", "db", "DB 백업 예약을 끔", "구성", "C-05", "systemctl disable --now opslab-backup-db-full.timer", "systemctl enable --now opslab-backup-db-full.timer"),
    ("D-04", "app", "표에 없는 포트를 여는 프로그램", "구성", "C-08", "systemd-run -q --unit opslab-extra python3 -m http.server 9999 -d /run/lock; sleep 1", "systemctl stop opslab-extra"),
    ("D-05", "ops", "Prometheus를 밖으로 엶", "구성", "C-09", *edit("/etc/systemd/system/prometheus.service", "s/127.0.0.1:9090/0.0.0.0:9090/", f"{UNIT} prometheus; sleep 2")),
    ("D-06", "web", "방화벽에 구멍", "차단", "N", "firewall-cmd -q --zone=opslab --add-port=3306/tcp", "firewall-cmd -q --reload"),
    ("D-07", "db", "필요한 방화벽 규칙이 빠짐", "차단", "N", f"firewall-cmd -q --zone=opslab --remove-rich-rule='{RULE}'", "firewall-cmd -q --reload"),
    ("D-08", "web", "root의 SSH 허용", "보안", "S-01", *edit("/etc/ssh/sshd_config.d/10-opslab.conf", "'s/^PermitRootLogin no/PermitRootLogin yes/'", RELOAD_SSH)),
    ("D-09", "app", "암호로 SSH 허용", "보안", "FR-06", *edit("/etc/ssh/sshd_config.d/10-opslab.conf", "'s/^PasswordAuthentication no/PasswordAuthentication yes/; /^AuthenticationMethods/d'", RELOAD_SSH)),
    ("D-10", "db", "접속 경고문을 끔", "보안", "S-22", *edit("/etc/ssh/sshd_config.d/10-opslab.conf", "'s/^Banner.*/Banner none/'", RELOAD_SSH)),
    ("D-11", "web", "짧은 암호 허용", "보안", "S-02", *edit("/etc/security/pwquality.conf.d/opslab.conf", "'s/minlen = 12/minlen = 6/'")),
    ("D-12", "app", "암호 사용 기간 없앰", "보안", "S-03", *edit("/etc/login.defs", "'s/^PASS_MAX_DAYS.*/PASS_MAX_DAYS 99999/'")),
    ("D-13", "db", "틀린 암호를 50번까지 허용", "권한", "S-04", *edit("/etc/security/faillock.conf", "'s/deny = 5/deny = 50/'")),
    ("D-14", "web", "목록에 없는 계정", "보안", "S-08", "useradd -M intruder", "userdel -r intruder 2>/dev/null; ! id intruder 2>/dev/null"),
    ("D-15", "app", "새 SUID 파일", "보안", "S-13", "install -m 4755 /usr/bin/true /usr/local/bin/opslab-suid", "rm /usr/local/bin/opslab-suid"),
    ("D-16", "db", "누구나 쓸 수 있는 파일", "보안", "S-14", "install -m 666 /dev/null /etc/opslab/open", "rm /etc/opslab/open"),
    ("D-17", "web", "su를 아무나 사용", "보안", "S-10", *edit("/etc/pam.d/su", "'/pam_wheel.so use_uid/d'")),
    ("D-18", "app", "접속 유지 시간 제한을 없앰", "보안", "S-11", *edit("/etc/profile.d/opslab.sh", "/TMOUT/d")),
    ("D-19", "web", "웹 서버 버전 노출", "보안", "S-24", *edit("/etc/nginx/nginx.conf", "'s/server_tokens off/server_tokens on/'", "systemctl reload nginx; sleep 1")),
    ("D-20", "web", "TLS 1.1 허용", "보안", "FR-09", TLS11, "rm -f /run/opslab-rsa.* /etc/systemd/system/nginx.service.d/zz-break.conf; cp -a /run/opslab-nginx.conf /etc/nginx/nginx.conf; rm /run/opslab-nginx.conf; systemctl daemon-reload; systemctl restart nginx; sleep 1"),
    ("D-21", "db", "업무 계정에 지우기 권한", "보안", "S-26", "mariadb -e \"grant delete on opslab.checks to opsapp@'10.77.0.12'\"", "mariadb -e \"revoke delete on opslab.checks from opsapp@'10.77.0.12'\""),
    ("D-22", "app", "운영자에게 모든 sudo", "권한", "P-03", "echo 'oper01 ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/99-break; chmod 440 /etc/sudoers.d/99-break", "rm /etc/sudoers.d/99-break; systemctl enable --now rsyslog; systemctl restart sshd"),
    ("D-23", "ops", "조회자가 로그를 고칠 수 있음", "권한", "P-07", "chmod g+w /srv/ops/logs/general/web/$(date +%F).log", "chmod g-w /srv/ops/logs/general/web/$(date +%F).log"),
    ("D-24", "web", "로그를 보내지 않음", "기능", "FR-11", *edit("/etc/rsyslog.conf", "'s/port=\"6514\"/port=\"6515\"/'", "systemctl restart rsyslog")),
    ("D-25", "ops", "접속 기록을 9일만 보관", "기능", "FR-12", *edit("/usr/local/sbin/opslab-log-retention", "s/+365/+9/")),
    ("D-26", "ops", "SSH 반복 실패를 막지 않음", "기능", "FR-08", *edit("/etc/ssh/sshd_config.d/10-opslab.conf", "'s/^PerSourcePenalties .*/PerSourcePenalties no/'", RELOAD_SSH)),
    ("D-27", "db", "DB 지표가 끊김", "기능", "FR-16", "systemctl stop mysqld_exporter; sleep 20", "systemctl start mysqld_exporter; sleep 20"),
    ("D-28", "ops", "백업을 지울 수 있게 엶", "백업", "FR-15", *edit("/etc/systemd/system/opslab-rest-server.service", "'s/ --append-only//'", f"{UNIT} opslab-rest-server; sleep 1")),
    ("D-29", "db", "표의 내용이 빠진 백업", "백업", "FR-14", *edit("/usr/local/sbin/opslab-backup", "'s/--single-transaction/--single-transaction --no-data/'")),
    ("D-30", "app", "예약 작업의 제한 시간을 없앰", "백업", "FR-13", *edit("/usr/local/sbin/opslab-job", "'s/^timeout -k 10 [^ ]* //'")),
]


def attempt(number, server, title, group, wanted, broke, restore):
    path = f"/run/opslab-detect-{number}.json"
    code, out = sh(server, f"set -e\n{broke}")
    try:
        if code:
            record(number, server, title, False, f"망가뜨리지 못함: {out}")
            return
        command = ["python3", os.path.join(os.path.dirname(__file__), "server_test.py"), "--only", group, "--out", path]
        subprocess.run(command + ([] if group in ("차단", "백업") else ["--server", server]), stdout=subprocess.DEVNULL, timeout=600)
        with open(path, encoding="utf-8") as lines:
            failed = [r for r in map(json.loads, lines) if not r["pass"]]
        ids = sorted({r["id"] for r in failed})
        record(number, server, f"{title} → {wanted}", wanted in ids, f"실패한 시험: {', '.join(ids) or '없음'}")
    finally:
        code, out = sh(server, restore)
        if code:
            record(number, server, f"{title} 되돌리기", False, out)
        if os.path.exists(path):
            os.remove(path)
        print(f"{number} 끝", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default=".")
    parser.add_argument("--out")
    args = parser.parse_args()
    started = time.time()
    connect()
    chosen = [b for b in BREAKS if re.search(args.only, b[0])]
    # 서버가 다르면 서로 영향을 주지 않으므로 함께 돌리고, 네 서버를 모두 쓰는 시험은 하나씩 돌린다
    alone = [b for b in chosen if b[3] in ("차단", "백업")]

    def line(server):
        for b in chosen:
            if b[1] == server and b not in alone:
                attempt(*b)
    together([(line, s) for s in SERVERS])
    for b in alone:
        attempt(*b)
    if any(b[0] in ("D-28", "D-29") for b in chosen):
        # 일부러 망가뜨린 백업이 최신으로 남지 않게 정상 백업을 새로 받는다
        record("D-정리", "db", "지워지거나 망가진 백업을 새로 받음", sh("db", "systemctl start opslab-backup-db-full opslab-backup-etc")[0] == 0)
        record("D-정리", "ops", "복원 확인이 다시 성공", sh("ops", "systemctl start opslab-restore-verify")[0] == 0)
    # 망가뜨린 흔적이 남지 않았는지 코드와 비교한다
    _, out = sh("ops", "systemctl start opslab-drift; cat /var/lib/opslab/textfile/drift.prom", 300)
    record("D-정리", "ops", "네 서버 모두 코드와 다른 항목 0개", re.findall(r"} (\d+)", out) == ["0"] * 4, out)
    finish(args.out, started)


if __name__ == "__main__":
    main()
