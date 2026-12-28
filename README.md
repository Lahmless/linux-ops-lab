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

## 시험 결과

<table align="center">
  <tr><th>시험</th><th>확인한 내용</th><th>통과</th></tr>
  <tr><td>구성</td><td>서비스, 버전, 파일 권한, 예약 작업, 열린 포트</td><td>63 / 63</td></tr>
  <tr><td>보안 점검</td><td>계정, 암호 정책, SSH, TLS 등 점검표 26개</td><td>98 / 98</td></tr>
  <tr><td>접속 차단</td><td>서버 사이 접속 조합 180개(허용 17, 차단 163)와 ping</td><td>196 / 196</td></tr>
  <tr><td>권한</td><td>관리자, 운영자, 조회자가 할 수 있는 일과 없는 일</td><td>107 / 107</td></tr>
  <tr><td>기능</td><td>로그 모으기, 백업과 복원, SSH 반복 실패 차단</td><td>38 / 38</td></tr>
  <tr><td>PC에서 확인</td><td>PC 접속, 계정 막기, 저장소에 비밀값이 없는지</td><td>31 / 31</td></tr>
  <tr><td>보안 업데이트</td><td>한 대씩 적용하고, 실패하면 다음 서버로 가지 않는지</td><td>14 / 14</td></tr>
  <tr><td>시험의 검출력</td><td>설정 30곳을 일부러 망가뜨려 시험이 잡는지</td><td>30 / 30</td></tr>
</table>

- 빈 상태에서 명령 한 번으로 점검용 페이지가 열릴 때까지 2분 42초가 걸립니다(이미지를 받아 둔 상태).
- 아무것도 하지 않은 6시간 동안 알림이 0건이었고, 지표에도 빈 구간이 없었습니다.

## 장애 훈련 결과

장애마다 세 번씩 냈고, 시간은 가운데 값입니다. 목표 시간은 10가지 모두 지켰습니다.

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

## 찾아서 고친 문제

<table align="center">
  <tr><th>문제</th><th>원인</th><th>고친 방법</th></tr>
  <tr><td>지운 표를 되살린 뒤 화면은 정상인데 596건 중 252건이 없음</td><td>앞서 되살린 작업이 변경 기록에 섞여 다음 복구가 도중에 멈춤</td><td>복구할 내용을 모두 만든 뒤에만 DB를 바꾸고, 되살린 작업은 기록에 남기지 않음. 이후 세 번 모두 그대로 되살림</td></tr>
  <tr><td>백업 보관소가 꺼져도 실패 알림이 오지 않음</td><td>백업 프로그램이 실패로 끝나지 않고 계속 다시 시도함</td><td>제한 시간 5분을 둠. 보관소를 끈 뒤 5분 20초 만에 알림이 옴</td></tr>
  <tr><td>nginx를 강제 종료하면 다시 켜지지 않음</td><td>기본 설정에 자동 재시작이 없음</td><td>MariaDB와 방화벽까지 자동 재시작을 넣고, 강제 종료해 확인</td></tr>
</table>

## 단계별 산출물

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
- 보안 점검표는 KISA의 가이드를 참고해 골랐지만 가이드의 항목 번호와는 대조하지 못했습니다. 공식 평가를 대신하지 않습니다.
- 문서와 코드는 Claude(AI)의 도움을 받아 작성했습니다. 시험과 훈련 결과는 실제로 실행한 값입니다.
- 사용한 프로그램은 각 원저작자의 라이선스를 따르며, 버전과 출처는 [설계서](docs/02_설계서.md)에 있습니다.

---

© 2026 Jong Seo Im. All rights reserved. 자세한 내용은 [LICENSE](LICENSE)를 참고하세요.
