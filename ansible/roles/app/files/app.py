# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""점검용 페이지. 열 때마다 DB에 시각을 한 줄 저장하고 마지막 저장 시각을 보여 준다."""
import configparser
import logging
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pymysql

config = configparser.ConfigParser()
with open("/etc/opslab/app.ini", encoding="utf-8") as f:
    config.read_file(f)
DB = dict(config["db"], connect_timeout=3, read_timeout=5, write_timeout=5, autocommit=True)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

PAGE = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>점검용 페이지</title>
<style>body{{font-family:sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem;line-height:1.7}}</style></head>
<body><h1>{status}</h1><p>{detail}</p><footer>© 2026 Jong Seo Im</footer></body></html>
"""


def record():
    """시각을 저장하고 (번호, 이번 시각, 바로 앞 시각)을 돌려준다."""
    now = datetime.now()
    with pymysql.connect(**DB) as connection, connection.cursor() as cursor:
        cursor.execute("INSERT INTO checks (checked_at) VALUES (%s)", (now,))
        number = cursor.lastrowid
        cursor.execute("SELECT checked_at FROM checks WHERE id < %s ORDER BY id DESC LIMIT 1", (number,))
        previous = cursor.fetchone()
    return number, now, previous[0] if previous else None


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "opslab", ""

    def do_GET(self):
        if self.path != "/":
            self.reply(404, "없는 주소", "점검용 페이지는 / 하나뿐입니다.")
            return
        try:
            number, now, previous = record()
        except pymysql.MySQLError as error:
            logging.error("DB 저장 실패: %s", error)
            self.reply(503, "장애", "DB에 저장하지 못했습니다.")
            return
        before = f"{previous:%Y-%m-%d %H:%M:%S}" if previous else "없음"
        self.reply(200, "정상", f"{number}번째 기록을 {now:%Y-%m-%d %H:%M:%S}에 저장했습니다. 바로 앞 기록: {before}")

    def reply(self, code, status, detail):
        if "text/plain" in self.headers.get("Accept", ""):
            kind, text = "text/plain", f"{status}\n{detail}\n"
        else:
            kind, text = "text/html", PAGE.format(status=status, detail=detail)
        body = text.encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        """접속 기록은 nginx가 남긴다."""


if __name__ == "__main__":
    logging.info("점검용 페이지 시작")
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
