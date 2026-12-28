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

서버를 만드는 데서 끝내지 않고, 고장 났을 때 얼마 만에 알아차리고 되살리는지까지 확인한 학습 프로젝트입니다. PC의 Docker 컨테이너 안에서 `systemd`를 실행해 서버 한 대처럼 쓰고, 요구분석부터 운영까지 폭포수 순서로 진행하며 단계마다 문서와 코드를 남겼습니다.

## 확인한 결과

<table align="center">
  <tr><th>확인한 것</th><th>결과</th></tr>
  <tr><td>서버 시험 502건, PC 31건</td><td>모두 통과. 설정을 일부러 망가뜨린 30곳도 시험이 모두 잡음</td></tr>
  <tr><td>서버 사이 접속 조합 180개</td><td>허용한 17개만 연결되고 나머지 163개는 방화벽이 막음</td></tr>
  <tr><td>장애 10가지 세 번씩 발생</td><td>모두 목표 시간 안에 복구</td></tr>
  <tr><td>실수로 지운 DB 표 복구</td><td>처음에는 화면이 정상인데 596건 중 252건이 없었음. 복구 순서를 고친 뒤 모두 원래와 같음</td></tr>
  <tr><td>백업 보관소가 꺼진 상황</td><td>처음에는 실패 알림이 없었음. 제한 시간 5분을 둔 뒤 5분 20초 만에 알림이 옴</td></tr>
  <tr><td>아무것도 하지 않은 6시간</td><td>알림 0건, 지표에 빈 구간 없음</td></tr>
  <tr><td>빈 상태에서 서버 4대 구축</td><td>명령 한 번으로 2분 42초(이미지를 받아 둔 상태)</td></tr>
</table>

모두 개인 PC에서 잰 값이며, 측정 조건과 전체 결과는 아래 문서에 있습니다.

## 단계별 산출물

<table align="center">
  <tr><th>단계</th><th>문서</th><th>코드</th></tr>
  <tr><td>1. 요구분석</td><td><a href="docs/01_요구사항정의서.md">요구사항 정의서</a></td><td></td></tr>
  <tr><td>2. 설계</td><td><a href="docs/02_설계서.md">설계서</a>, <a href="docs/02_접속허용표.md">접속 허용표</a>, <a href="docs/02_보안점검표.md">보안 점검표</a></td><td><a href="compose.yaml">서버 구성</a>, <a href="ansible/group_vars/all/access.yml">접속 규칙</a></td></tr>
  <tr><td>3. 구축</td><td><a href="docs/03_구축명세서.md">구축 명세서</a></td><td><a href="ansible/site.yml">전체 배포</a>, <a href="ansible/roles/firewall">방화벽</a>, <a href="ansible/roles/monitoring">모니터링</a>, <a href="ansible/roles/backup">백업</a></td></tr>
  <tr><td>4. 시험</td><td><a href="docs/04_시험결과서.md">시험 결과서</a></td><td><a href="tests/server_test.py">서버 시험</a>, <a href="tests/pc_test.ps1">PC 시험</a>, <a href="tests/detect_test.py">검출 시험</a>, <a href="tests/results">결과 원본</a></td></tr>
  <tr><td>5. 장애 훈련</td><td><a href="docs/05_장애보고서.md">장애 보고서</a></td><td><a href="drills/drill.py">훈련 스크립트</a>, <a href="drills/results.jsonl">측정 기록</a></td></tr>
  <tr><td>6. 운영</td><td><a href="docs/06_운영매뉴얼.md">운영 매뉴얼</a></td><td><a href="tests/daily_check.py">일일 점검</a>, <a href="ansible/update.yml">보안 업데이트</a>, <a href="lab.ps1">실행 명령</a></td></tr>
</table>

## 장애 훈련 결과

장애마다 세 번씩 냈고, 시간은 가운데 값입니다. 복구 목표 시간은 10가지 모두 지켰습니다.

<table align="center">
  <tr><th>일부러 낸 장애</th><th>알림까지</th><th>되살리기까지</th></tr>
  <tr><td>업무 프로그램이 죽음</td><td>25초</td><td>2초(자동)</td></tr>
  <tr><td>설정 오류로 계속 죽음</td><td>53초</td><td>72초</td></tr>
  <tr><td>로그가 쌓여 디스크가 가득 차 감</td><td>54초</td><td>56초</td></tr>
  <tr><td>인증서 만료 임박</td><td>24초</td><td>34초</td></tr>
  <tr><td>메모리 부족으로 강제 종료</td><td>36초</td><td>48초</td></tr>
  <tr><td>방화벽을 잘못 바꿔 DB 연결이 끊김</td><td>54초</td><td>71초</td></tr>
  <tr><td>DB 표를 실수로 지움</td><td>55초</td><td>58초</td></tr>
  <tr><td>DB 서버를 데이터까지 잃음</td><td>69초</td><td>1분 58초</td></tr>
  <tr><td>서버가 강제로 꺼졌다 켜짐</td><td>25초</td><td>1초 이내(자동)</td></tr>
  <tr><td>백업이 조용히 멈춤</td><td>83초</td><td>87초</td></tr>
</table>

되살린 시간은 정해 둔 명령을 스크립트가 바로 실행한 시간입니다. 사람이 원인을 판단하는 시간은 들어 있지 않습니다. 회차별 값과 원인을 찾은 과정은 [장애 보고서](docs/05_장애보고서.md)에 있습니다.

## 서버 구성

<table align="center">
  <tr><th>서버</th><th>역할</th></tr>
  <tr><td><code>ops</code></td><td>관리, 로그 모으기, 모니터링과 알림, 백업 보관</td></tr>
  <tr><td><code>web</code></td><td>HTTPS를 받는 nginx</td></tr>
  <tr><td><code>app</code></td><td>열 때마다 DB에 시각을 저장하는 점검용 페이지</td></tr>
  <tr><td><code>db</code></td><td>MariaDB</td></tr>
</table>

서버 사이의 접속은 [접속 허용표](docs/02_접속허용표.md)에 있는 것만 열려 있고, 방화벽 설정과 시험이 같은 표를 기준으로 합니다. PC에서 들어오는 포트는 `127.0.0.1`에만 열어 두었습니다.

## 실행

Windows와 Docker Desktop에서 확인했습니다. PC의 80, 443, 2222, 3000번 포트가 비어 있어야 합니다.

```powershell
.\lab.ps1 up      # 서버 4대 만들기
.\lab.ps1 test    # 전체 시험
.\drills\drill.ps1 DR-01 -Rounds 1    # 장애 하나 내 보기
.\lab.ps1 daily   # 일일 점검
```

점검용 페이지는 `https://localhost`, 그래프는 `https://localhost:3000`에서 봅니다. 직접 만든 인증서라 브라우저가 경고를 보여 줍니다. 자세한 방법은 [운영 매뉴얼](docs/06_운영매뉴얼.md)에 있습니다.

## 프로젝트 구조

```text
linux-ops-lab/
├── image/       # 서버 4대가 함께 쓰는 Rocky Linux 이미지
├── ansible/     # 계정, 방화벽, 서비스, 모니터링, 백업 설정
├── tests/       # 서버와 PC 시험, 일일 점검, 결과 원본
├── drills/      # 장애 훈련과 측정 기록
├── versions/    # 서버별 패키지 버전
├── docs/        # 단계별 문서
└── lab.ps1      # 구축, 시험, 점검 명령
```

## 제한 사항

- 컨테이너는 PC의 커널을 함께 쓰므로 커널 설정, SELinux, 디스크 분할은 다루지 않습니다. 실제 정전과 서버 재부팅도 확인하지 못했습니다.
- 보안 점검표는 KISA의 가이드를 참고해 골랐지만 가이드의 항목 번호와는 대조하지 못했습니다. 공식 평가를 대신하지 않습니다.
- 사용한 프로그램은 각 원저작자의 라이선스를 따르며, 버전과 출처는 [설계서](docs/02_설계서.md)에 있습니다.

## AI 활용

문서와 코드는 Claude(AI)의 도움을 받아 작성했습니다. 시험과 훈련 결과는 실제로 실행한 값입니다.

---

© 2026 Jong Seo Im. All rights reserved. 자세한 내용은 [LICENSE](LICENSE)를 참고하세요.
