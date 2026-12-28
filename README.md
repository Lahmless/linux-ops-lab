# linux-ops-lab

> 리눅스 서버 4대를 구축하고, 장애를 일부러 내서 복구 시간을 재는 서버 운영 실습

<p align="center">
  <img src="https://img.shields.io/badge/Rocky%20Linux-10B981?style=flat-square&logo=rockylinux&logoColor=white" alt="Rocky Linux">
  <img src="https://img.shields.io/badge/Ansible-EE0000?style=flat-square&logo=ansible&logoColor=white" alt="Ansible">
  <img src="https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker">
  <img src="https://img.shields.io/badge/Prometheus-E6522C?style=flat-square&logo=prometheus&logoColor=white" alt="Prometheus">
  <img src="https://img.shields.io/badge/Grafana-F46800?style=flat-square&logo=grafana&logoColor=white" alt="Grafana">
  <img src="https://img.shields.io/badge/MariaDB-003545?style=flat-square&logo=mariadb&logoColor=white" alt="MariaDB">
  <img src="https://img.shields.io/badge/nginx-009639?style=flat-square&logo=nginx&logoColor=white" alt="nginx">
</p>

- 진행 기간: 2026.12
- 참여 인원: 1명(개인 프로젝트)

## 문제와 목적

서버를 만드는 방법은 쉽게 찾을 수 있지만, **고장 났을 때 얼마 만에 알아차리고 되살리는지**는 직접 해 봐야 알 수 있습니다. 이 프로젝트는 작은 전산실을 코드로 만들고, 장애 10가지를 세 번씩 일부러 내서 그 시간과 과정을 기록했습니다.

## 구조

PC의 Docker 컨테이너 안에서 `systemd`를 실행해 서버 한 대처럼 씁니다.

<table align="center">
  <tr><th>서버</th><th>역할</th></tr>
  <tr><td><code>ops</code></td><td>관리, 로그 모으기, 모니터링과 알림, 백업 보관</td></tr>
  <tr><td><code>web</code></td><td>HTTPS를 받는 nginx</td></tr>
  <tr><td><code>app</code></td><td>열 때마다 DB에 시각을 저장하는 점검용 페이지</td></tr>
  <tr><td><code>db</code></td><td>MariaDB</td></tr>
</table>

서버 사이의 접속은 [접속 허용표](docs/02_접속허용표.md)에 있는 것만 열려 있고, 방화벽 설정과 시험이 같은 표를 기준으로 합니다. PC 밖에서는 어떤 서버에도 접속할 수 없습니다.

## 결과

- **명령 한 번으로 다시 만들기:** 빈 상태에서 점검용 페이지가 열릴 때까지 2분 42초가 걸립니다(이미지를 받아 둔 상태).
- **시험이 믿을 만한지까지 시험:** 자동 시험 533개가 통과했고, 설정 30곳을 일부러 망가뜨려 시험이 모두 잡는 것을 확인했습니다.
- **장애 10가지의 시간 목표를 모두 지킴:** 알림은 가운데 값으로 24~83초 만에 왔습니다. DB 서버를 데이터까지 지운 장애는 약 2분 만에 되살렸습니다.
- **지키지 못한 목표도 기록:** 지운 표를 되살리는 훈련의 3회차에서 596건 중 252건을 잃었습니다. 화면은 "정상"이었고 건수를 비교해서 알았습니다. 원인을 고친 뒤 세 번 연속 그대로 되살렸습니다([장애 보고서](docs/05_장애보고서.md)).
- **정상일 때는 조용함:** 아무것도 하지 않은 6시간 동안 알림이 0건이었고, 지표에도 빈 구간이 없었습니다.

## 담당한 일

혼자 진행했습니다. 요구분석부터 운영까지 폭포수 순서로 하고 단계마다 문서와 코드를 남겼습니다. 문서와 코드는 Claude(AI)의 도움을 받아 작성했습니다.

<table align="center">
  <tr><th>단계</th><th>문서</th></tr>
  <tr><td>1. 요구분석</td><td><a href="docs/01_요구사항정의서.md">요구사항 정의서</a></td></tr>
  <tr><td>2. 설계</td><td><a href="docs/02_설계서.md">설계서</a>, <a href="docs/02_접속허용표.md">접속 허용표</a>, <a href="docs/02_보안점검표.md">보안 점검표</a></td></tr>
  <tr><td>3. 구축</td><td><a href="docs/03_구축명세서.md">구축 명세서</a></td></tr>
  <tr><td>4. 시험</td><td><a href="docs/04_시험결과서.md">시험 결과서</a></td></tr>
  <tr><td>5. 장애 훈련</td><td><a href="docs/05_장애보고서.md">장애 보고서</a></td></tr>
  <tr><td>6. 운영</td><td><a href="docs/06_운영매뉴얼.md">운영 매뉴얼</a></td></tr>
</table>

## 실행

Windows와 Docker Desktop에서 확인했습니다. PC의 80, 443, 2222, 3000번 포트가 비어 있어야 합니다.

```powershell
.\lab.ps1 up      # 서버 4대 만들기
.\lab.ps1 test    # 전체 시험
.\drills\drill.ps1 DR-01 -Rounds 1    # 장애 하나 내 보기
.\lab.ps1 daily   # 일일 점검
```

점검용 페이지는 `https://localhost`, 그래프는 `https://localhost:3000`에서 봅니다. 직접 만든 인증서라 브라우저가 경고를 보여 줍니다. 자세한 방법은 [운영 매뉴얼](docs/06_운영매뉴얼.md)에 있습니다.

## 제한 사항과 출처

- 컨테이너는 PC의 커널을 함께 쓰므로 커널 설정, SELinux, 디스크 분할은 다루지 않습니다. 실제 정전과 서버 재부팅도 확인하지 못했습니다.
- 되살린 시간은 정해 둔 명령을 스크립트가 바로 실행한 시간입니다. 사람이 원인을 판단하는 시간은 들어 있지 않습니다.
- 보안 점검표는 KISA의 가이드를 참고해 골랐지만 가이드의 항목 번호와는 대조하지 못했습니다. 공식 평가를 대신하지 않습니다.
- 사용한 프로그램은 각 원저작자의 라이선스를 따르며, 버전과 출처는 [설계서](docs/02_설계서.md)에 있습니다.

---

© 2026 Jong Seo Im. All rights reserved. 자세한 내용은 [LICENSE](LICENSE)를 참고하세요.
