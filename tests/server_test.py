#!/usr/bin/env python3
# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""구성, 보안 점검표, 접속 차단, 권한 시험. ops에서 실행한다.

  python3 server_test.py [--only 정규식] [--server 이름] [--out 결과 파일]
기대값은 설정 코드가 아니라 설계 문서에서 옮겼다. 설정과 시험이 같은 값을 보면 둘 다 틀려도 통과하기 때문이다.
"""
import argparse
import json
import re
import shlex
import time
import urllib.parse
import urllib.request

from common import SERVERS, allowed_access, connect, finish, record, sh, together

ALL = list(SERVERS)
SERVICES = {
    "ops": "grafana-server prometheus alertmanager blackbox_exporter mailpit opslab-rest-server",
    "web": "nginx", "app": "opslab-app", "db": "mariadb mysqld_exporter"}
COMMON = " sshd firewalld rsyslog node_exporter opslab-cgroup-metrics"
PROGRAMS = {  # 설계서 4장
    "ops": {"rpm -q --qf %{VERSION} ansible-core": "2.16.19", "rpm -q --qf %{VERSION} grafana": "12.4.3",
            "prometheus --version": "3.17.0", "alertmanager --version": "0.35.1", "blackbox_exporter --version": "0.30.0",
            "node_exporter --version": "1.13.1", "restic version": "0.20.0", "rest-server --version": "0.15.0",
            "mailpit version --no-release-check": "1.35.1"},
    "web": {"rpm -q --qf %{VERSION} nginx": "1.26.3"},
    "app": {"rpm -q --qf %{VERSION} python3": "3.12.16"},
    "db": {"rpm -q --qf %{VERSION} mariadb-server": "10.11.19", "mysqld_exporter --version": "0.21.0"}}
TIMERS = {  # 설계서 5, 7, 8, 9장
    "ops": {"opslab-backup-etc": "02:00:00", "opslab-restore-verify": "Sun *-*-* 03:00:00", "opslab-cert-renew": "*-*-*",
            "opslab-drift": "*-*-*", "opslab-log-retention": "*-*-*", "opslab-backup-prune": "*-*-*"},
    "web": {"opslab-backup-etc": "02:00:00"}, "app": {"opslab-backup-etc": "02:00:00"},
    "db": {"opslab-backup-etc": "02:00:00", "opslab-backup-db-full": "01:30:00", "opslab-backup-db-binlog": "00/30:00"}}
MODES = {  # 비밀값이 든 파일과 보안 설정 파일: 권한 소유자 그룹
    "ops": {"/srv/ops/secrets": "700 root root", "/srv/ops/pki/ca.key": "600 root root", "/srv/ops/backup": "700 restserver restserver",
            "/srv/ops/logs": "2750 root opslab-log", "/etc/opslab/htpasswd": "640 root restserver",
            "/etc/grafana/grafana.ini": "640 root grafana", "/etc/opslab/tls.key": "640 root opslab-tls"},
    "web": {"/etc/opslab/tls.key": "640 root opslab-tls"}, "app": {"/etc/opslab/app.ini": "640 root opsapp"}, "db": {}}
LOGINS = {"ops": "admin01 deploy oper01 root view01", "web": "admin01 deploy oper01 root",
          "app": "admin01 deploy oper01 root", "db": "admin01 deploy oper01 root"}
OPERATOR = {"ops": "prometheus alertmanager grafana-server rsyslog", "web": "nginx rsyslog",
            "app": "opslab-app rsyslog", "db": "mariadb rsyslog"}


def expect(number, server, title, script, wanted, timeout=120):
    """출력이 wanted와 같아야 통과. wanted가 정규식 객체면 맞는지 본다."""
    code, out = sh(server, script, timeout)
    ok = bool(wanted.search(out)) if hasattr(wanted, "search") else out == wanted
    record(number, server, title, ok, out if ok else f"기대: {getattr(wanted, 'pattern', wanted)!r} / 실제({code}): {out!r}")


# ---------- 구성
def config(s):
    names = SERVICES[s] + COMMON
    expect("C-01", s, "서비스가 켜져 있고 부팅 때 시작함",
           f"for x in {names}; do echo $(systemctl is-active $x) $(systemctl is-enabled $x); done | sort | uniq -c | sed 's/^ *//'",
           f"{len(names.split())} active enabled")
    expect("C-02", s, "실패한 서비스 없음", "systemctl --failed --plain --no-legend", "")
    for command, version in PROGRAMS[s].items():
        expect("C-03", s, f"버전 {command.split()[-1] if command.startswith('rpm') else command.split()[0]} {version}",
               f"{command} 2>&1 | head -3", re.compile(rf"(^|[^0-9.]){re.escape(version)}($|[^0-9])", re.M))
    for path, mode in MODES[s].items():
        expect("C-04", s, f"파일 권한 {path}", f"stat -c '%a %U %G' {path}", mode)
    expect("C-04", s, "파일 권한 /etc/opslab/restic.env", "stat -c '%a %U %G' /etc/opslab/restic.env", "600 root root")
    for name, when in TIMERS[s].items():
        expect("C-05", s, f"예약 작업 {name}", f"systemctl is-active {name}.timer; systemctl show {name}.timer -p TimersCalendar",
               re.compile(rf"^active\n.*OnCalendar={'.*' if not when.startswith('Sun') else ''}{re.escape(when)}", re.S))
    expect("C-06", s, "메모리 한도", "cat /sys/fs/cgroup/memory.max", str({"ops": 1536, "web": 512, "app": 512, "db": 1024}[s] << 20))
    expect("C-07", s, "시간대", "date +%Z", "KST")


def ports(s):
    """열린 포트가 접속 허용표 1장과 같은지(FR-07). 안에서만 쓰는 포트는 127.0.0.1에만 열려야 한다."""
    wanted = {p for _, target, p in allowed_access() if target == s}
    _, out = sh(s, "ss -Htln | awk '{print $4}'")
    seen = {tuple(a.rsplit(":", 1)) for a in out.split()}
    outside = {int(p) for a, p in seen if not a.startswith("127.")}
    record("C-08", s, "밖으로 열린 포트가 허용표와 같음", outside == wanted, f"기대 {sorted(wanted)} / 실제 {sorted(outside)}")
    inside = {int(p) for a, p in seen if a == "127.0.0.1"}
    wanted_in = {1025, 8025, 9090, 9093, 9100, 9115} if s == "ops" else set()
    record("C-09", s, "서버 안에서만 쓰는 포트", inside == wanted_in, f"기대 {sorted(wanted_in)} / 실제 {sorted(inside)}")


# ---------- 보안 점검표(docs/02_보안점검표.md)
def security(s):
    data = {"ops": "/srv/ops", "db": "/var/lib/mysql /var/lib/rsyslog"}.get(s, "/var/lib/rsyslog")
    methods = f"ssh -o PreferredAuthentications=none -o UserKnownHostsFile=/srv/ops/ssh/known_hosts -o ConnectTimeout=5 {{}}@{SERVERS[s]} true 2>&1"
    _, root = sh("ops", methods.format("root"))
    record("S-01", s, "root의 SSH 접속 거부", "Permission denied (publickey)." in root and sh(s, "sshd -T | grep -x 'permitrootlogin no'")[0] == 0, root)
    record("FR-06", s, "암호로 접속하는 방법이 없음(키만)", re.search(r"denied \(publickey\)\.", root) is not None, root)
    record("S-22", s, "로그인 전 경고문", "Authorized users only" in root, root)
    expect("S-02", s, "짧거나 단순한 암호 거부",
           "for p in Ab1xyzqwkmv abcdefghqzkwx Tq7mzkwrplvb; do echo $p | pwscore >/dev/null 2>&1 && echo 허용 || echo 거부; done | xargs", "거부 거부 허용")
    expect("S-03", s, "암호 사용 기간", "awk '/^PASS_M(AX|IN)_DAYS/{print $2}' /etc/login.defs | xargs; getent shadow admin01 | cut -d: -f4,5", "90 1\n1:90")
    expect("S-04", s, "암호 5번 실패 시 잠금(설정)", "grep -xE 'deny = 5' /etc/security/faillock.conf; grep -c pam_faillock /etc/pam.d/system-auth", re.compile(r"deny = 5\n[1-9]"))
    expect("S-05", s, "암호 파일 보호", "stat -c '%a %U' /etc/shadow; awk -F: '$2!=\"x\"' /etc/passwd", re.compile(r"^(0|400|600) root$"))
    expect("S-06", s, "UID 0은 root뿐", "awk -F: '$3==0{print $1}' /etc/passwd", "root")
    expect("S-07", s, "같은 UID 없음", "cut -d: -f3 /etc/passwd | sort | uniq -d", "")
    expect("S-08", s, "로그인할 수 있는 계정", "awk -F: '$7!~/(nologin|false|sync|shutdown|halt)$/{print $1}' /etc/passwd | sort | xargs", LOGINS[s])
    expect("S-09", s, "서비스 계정의 셸", "awk -F: '$3>0 && $3<1000 && $1!=\"deploy\" && $7!~/(nologin|false|sync|shutdown|halt)$/{print $1}' /etc/passwd", "")
    expect("S-10", s, "su는 관리자 그룹만", "grep -cE '^auth\\s+required\\s+pam_wheel.so use_uid' /etc/pam.d/su; getent group wheel | cut -d: -f4", "1\nadmin01")
    expect("S-11", s, "10분 동안 쓰지 않으면 끊김", "runuser -l admin01 -c 'echo $TMOUT; TMOUT=0' 2>&1", re.compile(r"^600\n.*readonly"))
    expect("S-12", s, "주요 파일의 소유자와 권한",
           "find /etc/passwd /etc/group /etc/shadow /etc/hosts /etc/rsyslog.conf /etc/ssh/sshd_config /etc/ssh/sshd_config.d /etc/sudoers /etc/sudoers.d "
           "/etc/profile.d /etc/firewalld -not -type l \\( -not -user root -o -perm /022 \\)", "")
    expect("S-13", s, "SUID·SGID 파일이 처음과 같음", "diff <(find / -xdev -type f -perm /6000 | sort) /var/lib/opslab/suid.baseline && wc -l < /var/lib/opslab/suid.baseline", re.compile(r"^\d+$"))
    expect("S-14", s, "누구나 쓸 수 있는 파일 없음", f"find / {data} -xdev -type f -perm -0002 -not -path '/tmp/*' -not -path '/var/tmp/*'", "")
    expect("S-15", s, "주인 없는 파일 없음", f"find / {data} -xdev \\( -nouser -o -nogroup \\)", "")
    expect("S-16", s, "umask", "for u in root deploy admin01; do runuser -l $u -c umask; done | xargs", "0022 0022 0022")
    expect("S-17", s, "예약 작업 파일은 root만 고침", "find /etc/cron* /etc/systemd/system /usr/lib/systemd/system -not -type l \\( -not -user root -o -perm /022 \\) 2>/dev/null", "")
    expect("S-19", s, "필요 없는 서비스 없음", "rpm -qa --qf '%{NAME}\\n' | grep -xE 'vsftpd|telnet-server|nfs-utils|rpcbind|net-snmp|tftp-server|rsh-server|cockpit'", "")
    expect("S-20", s, "적용할 보안 업데이트 0개", "dnf -q updateinfo list --security --updates 2>&1 | grep -c . || true", "0", 180)


def security_web():
    page = "curl -s --cacert /etc/opslab/ca.crt"
    expect("S-23", "web", "폴더 목록 보기 꺼짐", "nginx -T 2>/dev/null | grep autoindex | xargs", "autoindex off;")
    expect("S-24", "web", "웹 서버 버전 숨김", f"{page} -sI https://localhost/ | grep -i ^server | tr -d '\\r'; curl -sI http://localhost/ | grep -i ^server | tr -d '\\r'", "Server: nginx\nServer: nginx")
    expect("S-25", "web", "작업 프로세스는 root가 아님", "ps -C nginx -o user=,args= | awk '/worker/{print $1}' | sort -u", "nginx")
    expect("FR-09", "web", "HTTP는 HTTPS로 넘김", "curl -s -o /dev/null -w '%{http_code} %{redirect_url}' http://localhost/", "301 https://localhost/")
    for flag, name, wanted in (("tls1", "TLS 1.0", 0), ("tls1_1", "TLS 1.1", 0), ("tls1_2", "TLS 1.2", 1), ("tls1_3", "TLS 1.3", 1)):
        # 접속하는 쪽이 옛 방식을 쓸 수 있게 OS 정책을 풀고 시험한다. 그래야 서버가 거부했는지 알 수 있다
        _, out = sh("ops", f"export OPENSSL_CONF=/dev/null; echo | timeout 10 openssl s_client -connect web:443 -{flag} -cipher ALL:@SECLEVEL=0 2>&1")
        opened = re.search(r"Cipher is (?!\(NONE\))|New, TLSv", out) is not None and "(NONE)" not in out
        client = "no protocols available" in out
        record("FR-09", "web", f"{name} {'허용' if wanted else '거부'}", opened == bool(wanted) and not client, " ".join(re.findall(r"New,.*|.*alert.*|no protocols available", out))[:300])


def security_db():
    expect("S-26", "db", "이름 없는 계정과 원격 root 없음", "mariadb -NBe \"select user,host from mysql.user where user='' or (user='root' and host<>'localhost')\"", "")
    expect("S-26", "db", "업무 계정의 권한", "mariadb -NBe \"show grants for opsapp@'10.77.0.12'\" | sed 's/ IDENTIFIED.*//' | sort",
           "GRANT SELECT, INSERT ON `opslab`.* TO `opsapp`@`10.77.0.12`\nGRANT USAGE ON *.* TO `opsapp`@`10.77.0.12`")


def tls():
    for name in ("web", "ops"):
        expect("C-10", name, "인증서: 우리 기관이 발급, 이름 일치, 30일 넘게 남음, 90일 이하",
               f"c=/etc/opslab/tls.crt; openssl verify -CAfile /etc/opslab/ca.crt -verify_hostname {name} $c; openssl x509 -in $c -checkend 2592000 -noout; "
               "a=$(date -d \"$(openssl x509 -in $c -noout -startdate | cut -d= -f2)\" +%s); b=$(date -d \"$(openssl x509 -in $c -noout -enddate | cut -d= -f2)\" +%s); echo $(((b-a+86399)/86400))일; "
               "[ \"$(openssl x509 -in $c -noout -pubkey)\" = \"$(openssl pkey -in /etc/opslab/tls.key -pubout)\" ] && echo 키 일치",
               re.compile(r"tls\.crt: OK\nCertificate will not expire\n9[01]일\n키 일치"))


# ---------- 접속 차단(FR-07)
LISTEN = """import socket,sys,time
kept=[]
for p in map(int,sys.argv[2:]):
    s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    try: s.bind((sys.argv[1],p)); s.listen(50); kept.append(s)
    except OSError: s.close()
time.sleep(45)
"""
CONNECT = """import socket,sys,json
from concurrent.futures import ThreadPoolExecutor
def go(t):
    a,p=t.split(':'); s=socket.socket(); s.settimeout(2.5)
    try: s.connect((a,int(p))); return t,'열림'
    except (TimeoutError,socket.timeout): return t,'막힘'
    except OSError as e: return t,'오류 '+str(e.errno)
    finally: s.close()
def ping(a):
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM,socket.IPPROTO_ICMP); s.settimeout(2)
    try: s.sendto(bytes([8,0,0,0,0,1,0,1]),(a,0)); s.recv(100); return a,'열림'
    except (TimeoutError,socket.timeout): return a,'막힘'
with ThreadPoolExecutor(60) as x: print(json.dumps(dict(list(x.map(go,[t for t in sys.argv[1:] if ':' in t]))+list(x.map(ping,[t for t in sys.argv[1:] if ':' not in t])))))
"""


def python(server, code, *args, timeout=90, background=False):
    quoted = " ".join(shlex.quote(str(a)) for a in args)
    command = f"python3 -c {shlex.quote(code)} {quoted}"
    return sh(server, f"nohup {command} >/dev/null 2>&1 &" if background else command, timeout)


def access():
    allowed = allowed_access()
    all_ports = sorted({p for _, _, p in allowed} | {1025, 8025, 9090, 9093, 9115})
    # 프로그램이 없어서 접속이 안 된 것을 방화벽이 막은 것으로 세지 않도록, 빈 포트에는 잠시 받는 쪽을 띄운다
    together([(lambda s=s: python(s, LISTEN, SERVERS[s], *all_ports, background=True),) for s in ALL])
    time.sleep(2)

    def from_server(source):
        targets = [f"{SERVERS[t]}:{p}" for t in ALL if t != source for p in all_ports] + [SERVERS[t] for t in ALL if t != source]
        _, out = python(source, CONNECT, *targets)
        seen = json.loads(out.splitlines()[-1])
        for target in ALL:
            if target == source:
                continue
            for port in all_ports:
                wanted = "열림" if (source, target, port) in allowed else "막힘"
                got = seen[f"{SERVERS[target]}:{port}"]
                record("N", target, f"{source} → {target}:{port} {wanted}", got == wanted, got)
            wanted = "열림" if source == "ops" else "막힘"
            record("N-ping", target, f"{source} → {target} ping {wanted}", seen[SERVERS[target]] == wanted, seen[SERVERS[target]])

    def listening(server):
        _, out = sh(server, "ss -Htln | awk '{print $4}'")
        have = {int(a.rsplit(":", 1)[1]) for a in out.split() if not a.startswith("127.")}
        record("N-받는쪽", server, "시험한 모든 포트에 받는 쪽이 있었음", set(all_ports) <= have, sorted(set(all_ports) - have) or "모두 있음")
    together([(listening, s) for s in ALL])
    together([(from_server, s) for s in ALL])
    together([(sh, s, "pkill -f '[t]ime.sleep(45)' || true") for s in ALL])


# ---------- 권한(FR-04)
DENIED = re.compile(r"password is required|not allowed|not in the sudoers|Permission denied|Access denied|authentication|may not run", re.I)


def user_runs(number, server, user, command, allow, title=None):
    code, out = sh(server, f"cd /; runuser -u {user} -- bash -c {shlex.quote(command)} </dev/null 2>&1", 60)
    # 거부는 실패했다는 것만으로는 부족하다. 권한 때문에 실패했다는 문구까지 본다
    ok = code == 0 if allow else code != 0 and DENIED.search(out) is not None
    record(number, server, f"{user}: {title or command} {'가능' if allow else '거부'}", ok, f"({code}) {out[-250:]}")


def operator(s):
    for service in OPERATOR[s].split():
        user_runs("P-01", s, "oper01", f"sudo -n systemctl --no-pager status {service}", True)
        user_runs("P-02", s, "oper01", f"sudo -n systemctl restart {service}", True)
    for command in ("sudo -n id", "sudo -n bash", "sudo -n cat /etc/shadow", "sudo -n vi /etc/hosts", "sudo -n systemctl restart sshd",
                    "sudo -n systemctl stop rsyslog", "sudo -n systemctl disable rsyslog", "sudo -n systemctl status rsyslog",
                    "sudo -n systemctl --no-pager status rsyslog sshd", "sudo -n systemctl restart rsyslog sshd", "sudo -n -u admin01 id",
                    "cat /etc/shadow", "cat /etc/opslab/restic.env"):
        user_runs("P-03", s, "oper01", command, False)
    user_runs("P-04", s, "admin01", "sudo -n id", False, "암호 없이 sudo")
    _, password = sh("ops", "cut -d' ' -f1 /srv/ops/secrets/sudo_admin01")
    code, out = sh(s, f"cd /; runuser -u admin01 -- sudo -k -S -p '' id -u <<< {shlex.quote(password)} 2>&1")
    record("P-05", s, "admin01: 암호를 넣으면 모든 sudo 가능", code == 0 and out.endswith("0"), out)
    wrong = "for i in 1 2; do runuser -u admin01 -- sudo -k -S -p '' id -u <<< $'wrong1\\nwrong2\\nwrong3' >/dev/null 2>&1; done; "
    code, out = sh(s, f"cd /; {wrong} runuser -u admin01 -- sudo -k -S -p '' id -u <<< {shlex.quote(password)} 2>&1; "
                      f"echo ---; faillock --user admin01 --reset; runuser -u admin01 -- sudo -k -S -p '' id -u <<< {shlex.quote(password)}")
    locked, _, opened = out.partition("---")
    record("S-04", s, "5번 넘게 틀리면 맞는 암호도 거부, 풀면 다시 가능", not re.search(r"^0$", locked, re.M) and opened.strip().endswith("0"), out)


def viewer():
    today = time.strftime("%Y-%m-%d")
    for kind in ("general", "access"):
        user_runs("P-06", "ops", "view01", f"head -1 /srv/ops/logs/{kind}/web/{today}.log | grep -q .", True, f"{kind} 로그 보기")
    user_runs("P-07", "ops", "view01", f"echo x >> /srv/ops/logs/general/web/{today}.log", False, "로그 고치기")
    for command in ("sudo -n id", "sudo -n systemctl restart rsyslog", "cat /srv/ops/secrets/restic_db", "ls /srv/ops/backup", "cat /srv/ops/pki/ca.key", "cat /etc/shadow"):
        user_runs("P-07", "ops", "view01", command, False)
    user_runs("P-08", "ops", "oper01", "ls /srv/ops/logs", False, "모은 로그 보기")
    for s in ("web", "app", "db"):
        expect("P-09", s, "view01 계정이 없음", "id view01 2>&1", re.compile("no such user"))


def database():
    code = """import configparser,pymysql
c=configparser.ConfigParser(); c.read('/etc/opslab/app.ini'); d=c[c.sections()[0]]
k=pymysql.connect(host=d.get('host','10.77.0.13'),user=d['user'],password=d['password'],autocommit=True)
def t(q):
    try:
        with k.cursor() as u: u.execute(q); return 'ok'
    except pymysql.MySQLError as e: return str(e.args[0])
for q in ['select count(*) from opslab.checks','insert into opslab.checks (checked_at) values (now(3))','update opslab.checks set checked_at=now() where 1=0','delete from opslab.checks where 1=0','drop table opslab.checks','create table opslab.x(a int)','select * from mysql.user','create user x','flush binary logs']: print(q.split()[0],t(q))
"""
    _, out = python("app", code)
    wanted = {"select": "ok", "insert": "ok", "update": "1142", "delete": "1142", "drop": "1142", "create": "1142"}
    lines = [x.split() for x in out.splitlines()]
    for index, (word, got) in enumerate(lines if all(len(x) == 2 for x in lines) else [("출력", out)]):
        need = wanted.get(word) if index < 6 else {"select": "1142", "create": "1227", "flush": "1227"}.get(word)
        record("P-10", "db", f"업무 계정: {word}({'가능' if need == 'ok' else '거부'}) #{index + 1}", got == need, got)
    expect("P-11", "db", "root는 유닉스 소켓으로만 접속", "runuser -u nobody -- mariadb -uroot -e 'select 1' 2>&1", re.compile("Access denied"))


def grafana():
    _, password = sh("ops", "cut -d' ' -f1 /srv/ops/secrets/grafana_view01")
    curl = "curl -s -o /dev/null -w '%{http_code}' --cacert /etc/opslab/ca.crt"
    user = f"-u view01:{password}"
    for title, args, wanted in (("화면 보기", f"{user} https://ops:3000/api/dashboards/uid/opslab", "200"),
                                ("로그인하지 않고 보기", "https://ops:3000/api/dashboards/uid/opslab", "401"),
                                ("화면 고치기", f"{user} -H 'Content-Type: application/json' -d '{{\"dashboard\":{{\"title\":\"x\"}}}}' https://ops:3000/api/dashboards/db", "403"),
                                ("사용자 목록", f"{user} https://ops:3000/api/users", "403")):
        expect("P-12", "ops", f"Grafana view01: {title} {wanted}", f"{curl} {args}", wanted)


# ---------- 기능
def query(text):
    url = "http://127.0.0.1:9090/api/v1/query?" + urllib.parse.urlencode({"query": text})
    return json.load(urllib.request.urlopen(url, timeout=10))["data"]["result"]


def dashboard():
    _, password = sh("ops", "cut -d' ' -f1 /srv/ops/secrets/grafana_view01")
    _, out = sh("ops", f"curl -s --cacert /etc/opslab/ca.crt -u view01:{password} https://ops:3000/api/dashboards/uid/opslab")
    panels = json.loads(out)["dashboard"]["panels"]
    wanted = {"CPU 사용량(코어)": 4, "메모리 사용률(서버별 한도 기준)": 4, "디스크 사용률": 4, "점검용 페이지": 1, "DB 접속": 1,
              "인증서 남은 날(가장 짧은 것)": 1, "DB 전체 백업 뒤 지난 시간": 1, "변경 기록 백업 뒤 지난 시간": 1}
    for title, least in wanted.items():
        panel = next((p for p in panels if p["title"] == title), None)
        rows = query(panel["targets"][0]["expr"]) if panel else []
        servers = {r["metric"].get("server") for r in rows}
        ok = len(rows) >= least and (least == 1 or servers == set(ALL))
        record("FR-16", "ops", f"화면에 값이 있음: {title}", ok, [r["value"][1][:8] for r in rows][:5])
    down = [r["metric"].get("instance") for r in query("up == 0")]
    record("FR-16", "ops", "수집 대상 10개 모두 정상", not down and len(query("up")) == 10, down or len(query("up")))


def central_log(s):
    token = f"opslab-test-{s}-{time.time_ns()}"
    sh(s, f"logger -t opslab-test {token}; logger -p authpriv.info -t opslab-test {token}-auth; runuser -u admin01 -- sudo -n true >/dev/null 2>&1; true")
    look = (f"for i in $(seq 40); do a=$(grep -lr {token} /srv/ops/logs/general/{s} | wc -l); b=$(grep -lr {token}-auth /srv/ops/logs/access/{s} | wc -l); "
            "[ $a$b = 11 ] && break; sleep 0.5; done; echo $a$b")
    expect("FR-11", s, "서버에서 남긴 기록이 ops에 도착(일반, 접속)", look, "11") if s == "ops" else \
        record("FR-11", s, "서버에서 남긴 기록이 ops에 도착(일반, 접속)", (r := sh("ops", look))[1] == "11", r[1])
    today = time.strftime("%Y-%m-%d")
    expect_out = sh("ops", f"grep -c 'sudo' /srv/ops/logs/access/{s}/{today}.log")[1]
    record("S-21", s, "sudo 기록이 ops에 있음", expect_out.isdigit() and int(expect_out) > 0, expect_out)
    # 원래 서버에서 지워도 ops에는 남는다
    sh(s, f"sed -i '/{token}/d' /var/log/messages /var/log/secure")
    here, there = sh(s, f"cat /var/log/messages /var/log/secure | grep -c {token}")[1], sh("ops", f"grep -rh {token} /srv/ops/logs/*/{s} | wc -l")[1]
    record("FR-11", s, "원래 서버에서 지워도 ops에는 남음", here == "0" and there == "2", f"원래 {here}, ops {there}")
    sh(s, "systemctl kill -s HUP rsyslog")


def log_resend():
    """ops의 로그 수집이 멈춘 동안 남긴 기록이 나중에 도착하는지 본다(설계서 8장)."""
    token = f"opslab-resend-{time.time_ns()}"
    sh("ops", "systemctl stop rsyslog")
    time.sleep(2)
    for s in ("web", "app", "db"):
        sh(s, f"for i in 1 2 3; do logger -t opslab-test {token}-$i; done")
    time.sleep(3)
    sh("ops", "systemctl start rsyslog")
    for s in ("web", "app", "db"):
        expect_out = sh("ops", f"for i in $(seq 90); do n=$(grep -rhoE '{token}-[123]' /srv/ops/logs/general/{s} | sort -u | wc -l); [ $n = 3 ] && break; sleep 1; done; echo $n")[1]
        record("FR-11", s, "ops가 멈춘 동안의 기록 3건이 나중에 도착", expect_out == "3", f"{expect_out}건")


def log_modes():
    expect("FR-11", "ops", "모은 로그의 권한(폴더 750, 파일 640, 조회자 그룹)",
           "find /srv/ops/logs -mindepth 2 -not \\( -group opslab-log \\( -type d -perm 2750 -o -type f -perm 640 \\) \\)", "")


def rotate():
    expect("FR-12", "web", "20MB를 넘은 로그가 나뉘고 압축됨",
           "head -c 22000000 /dev/zero | tr '\\0' 'x' | fold -w 200 >> /var/log/messages; systemctl start logrotate; "
           "f=$(ls -t /var/log/messages-*.gz | head -1); [ $(zcat $f | wc -c) -gt 22000000 ] && [ $(stat -c %s /var/log/messages) -lt 1000000 ] && echo 정상; rm -f $f", "정상")
    expect("FR-12", "ops", "보관 기간이 지난 것만 지움(일반 90일, 접속 1년)",
           "d=$(mktemp -d); mkdir -p $d/general/web $d/access/web; for n in 89 92; do touch -d \"-$n days\" $d/general/web/$n.log.gz; done; "
           "for n in 92 364 367; do touch -d \"-$n days\" $d/access/web/$n.log.gz; done; echo old > $d/general/web/2020-01-01.log; touch -d '-1 day' $d/general/web/2020-01-01.log; "
           "opslab-log-retention $d; (cd $d; find . -type f | sort | xargs); find $d -delete",
           "./access/web/364.log.gz ./access/web/92.log.gz ./general/web/2020-01-01.log.gz ./general/web/89.log.gz")


def backup():
    # 원본이 바뀌지 않게 점검용 페이지를 잠시 멈추고, 백업을 임시 DB에 되살린 결과와 원본을 비교한다
    sums = "SELECT COUNT(*) FROM opslab.checks; CHECKSUM TABLE opslab.checks"
    sh("app", "systemctl stop opslab-app")
    try:
        _, original = sh("db", f"systemctl start opslab-backup-db-full && mariadb -NBe '{sums}'")
        code, _ = sh("ops", "systemctl start opslab-restore-verify", 180)
    finally:
        sh("app", "systemctl start opslab-app")
    _, log = sh("ops", "journalctl -u opslab-restore-verify --since -3min --no-pager -o cat")
    match = re.findall(r"opslab\.checks: (\d+)건.*?\nopslab\.checks\s+(\d+)", log, re.S)
    first, second = original.split("\n")[0], original.split()[-1]
    record("FR-14", "ops", "되살린 표의 건수와 체크섬이 원본과 같음", code == 0 and match and match[-1] == (first, second) and int(first) > 0, f"원본 {first}건 {second} / 되살린 것 {match[-1:]}")
    for s in SERVERS:
        # 제한 시간을 1초로 줄여, 끝나지 않는 작업이 실패(124)로 남는지 본다. 기록은 알림이 오기 전에 바로 지운다
        expect("FR-13", s, "끝나지 않는 예약 작업은 제한 시간 뒤 실패로 남음",
               "f=/var/lib/opslab/textfile/job_test-limit.prom; OPSLAB_JOB_LIMIT=1 timeout 5 opslab-job test-limit sleep 20; echo $?; grep -oE 'exit_code.* 124$' $f; rm -f $f",
               '124\nexit_code{task="test-limit"} 124')
    expect("FR-13", "ops", "오늘 받은 백업이 서버마다 있음",
           "for s in ops web app db; do export RESTIC_PASSWORD=$(< /srv/ops/secrets/restic_$s); "
           "runuser -u restserver -- restic --no-cache -q -r /srv/ops/backup/$s snapshots --json 2>/dev/null | python3 -c \"import json,sys,time;print('$s',*sorted({t for x in json.load(sys.stdin) if x['time'][:10]>=time.strftime('%Y-%m-%d',time.gmtime(time.time()-86400)) for t in x['tags']}))\"; done",
           "ops etc\nweb etc\napp etc\ndb db-binlog db-full etc")
    env = "set -a; . /etc/opslab/restic.env; set +a; "
    expect("FR-15", "db", "db의 접속 정보로 이미 보낸 백업을 지우지 못함",
           env + "n() { restic -q snapshots --json | python3 -c 'import json,sys;print(len(json.load(sys.stdin)))'; }; a=$(n); restic forget --tag db-full --keep-last 1 --prune >/tmp/forget 2>&1; echo $?; "
           "b=$(n); [ $a = $b ] && echo 그대로; grep -ciE 'forbidden|403' /tmp/forget; rm -f /tmp/forget; restic unlock -q >/dev/null 2>&1; true", re.compile(r"^[1-9]\d*\n그대로\n[1-9]"))
    expect("FR-15", "db", "보관소 주소로 직접 지우기도 거부",
           env + "ids=$(restic -q list snapshots); id=${ids%%$'\\n'*}; curl -s -o /dev/null -w '%{http_code}' --cacert /etc/opslab/ca.crt -u $RESTIC_REST_USERNAME:$RESTIC_REST_PASSWORD -X DELETE https://ops:8000/db/snapshots/$id", "403")
    expect("FR-15", "db", "다른 서버의 백업은 볼 수 없음", env + "curl -s -o /dev/null -w '%{http_code}' --cacert /etc/opslab/ca.crt -u $RESTIC_REST_USERNAME:$RESTIC_REST_PASSWORD https://ops:8000/web/config", re.compile("^(401|403)$"))
    expect("FR-15", "ops", "보관소 파일은 암호화되어 있음", "ls /srv/ops/backup/db/data | wc -l; grep -rlaE 'CREATE TABLE|INSERT INTO|checked_at' /srv/ops/backup/db | wc -l", re.compile(r"^[1-9]\d*\n0$"))


def ssh_penalty():
    """SSH를 여러 번 실패한 주소를 막고, 시간이 지나면 푼다(FR-08). 다른 접속을 막지 않게 안쪽 주소 127.0.0.9로 시험한다."""
    script = """k=$(mktemp -u); ssh-keygen -q -t ed25519 -N '' -f $k
t() { ssh -b 127.0.0.9 -i $k -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=5 oper01@127.0.0.1 true 2>&1 | tail -1; }
n=0; for i in $(seq 8); do r=$(t); case "$r" in *publickey*) n=$i;; *) echo "$n번 실패 뒤 차단: $r"; break;; esac; done
s=$(date +%s); while :; do r=$(t); case "$r" in *publickey*) echo "$(( $(date +%s)-s ))초 뒤 풀림"; break;; esac; [ $(( $(date +%s)-s )) -gt 200 ] && { echo 풀리지 않음; break; }; sleep 5; done; rm -f $k $k.pub"""
    expect("FR-08", "ops", "SSH를 여러 번 실패하면 막히고 시간이 지나면 풀림", script, re.compile(r"[3-5]번 실패 뒤 차단.*\n\d+초 뒤 풀림", re.S), 260)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default=".")
    parser.add_argument("--server")
    parser.add_argument("--out")
    args = parser.parse_args()
    started = time.time()
    connect()
    servers = [args.server] if args.server else ALL
    wanted = re.compile(args.only)
    groups = {"구성": [(f, s) for s in servers for f in (config, ports)] + [(tls,)],
              "보안": [(security, s) for s in servers] + [(security_web,), (security_db,)],
              "차단": [(access,)],
              "권한": [(operator, s) for s in servers] + [(viewer,), (grafana,)],
              # 앞의 시험이 MariaDB를 다시 시작하므로 끝난 뒤에 한다
              "권한(DB)": [(database,)],
              "기능": [(central_log, s) for s in servers] + [(log_modes,), (rotate,), (dashboard,), (ssh_penalty,)],
              "로그 다시 보내기": [(log_resend,)],
              "백업": [(backup,)]}
    for name, jobs in groups.items():
        if wanted.search(name):
            before = time.time()
            together(jobs)
            print(f"{name} 시험 끝: {time.time() - before:.0f}초", flush=True)
    finish(args.out, started)


if __name__ == "__main__":
    main()
