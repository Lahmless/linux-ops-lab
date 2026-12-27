# Copyright (c) 2026 Jong Seo Im. All rights reserved.
# PC에서 서버 4대를 만들고 다루는 명령.
#   up       이미지 만들기부터 점검용 페이지 확인까지
#   apply    설정만 다시 배포
#   drift    실제 설정이 코드와 다른 곳을 찾기(바꾸지 않음)
#   check    점검용 페이지와 서버 상태 확인
#   versions 설치된 패키지를 저장된 목록과 비교(-Save: 목록을 새로 저장)
#   test     4단계 시험 모두 실행
#   detect   일부러 망가뜨려 시험이 잡는지 확인
#   recover-db  잃어버린 db 서버를 새로 만들고 백업으로 되살리기
#   daily    일일 점검(바꾸지 않음)
#   update   보안 업데이트를 app, web, db, ops 순서로 한 대씩 적용
#   down     서버 끄기(데이터는 남음)
#   start    껐던 서버 켜기
#   destroy  서버와 데이터 볼륨을 모두 지우기(-Force 필요)
param(
  [ValidateSet('up', 'apply', 'drift', 'check', 'versions', 'test', 'detect', 'recover-db', 'daily', 'update', 'down', 'start', 'destroy')][string]$Command = 'up',
  [switch]$Save, [switch]$Force
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$Servers = [ordered]@{ ops = '10.77.0.10'; web = '10.77.0.11'; app = '10.77.0.12'; db = '10.77.0.13' }
$People = 'admin01', 'oper01', 'view01'
$Secrets = Join-Path $PSScriptRoot 'secrets'

function Invoke-Checked([string]$What, [scriptblock]$Block) {
  & $Block
  if ($LASTEXITCODE -ne 0) { throw "$What 실패(종료 코드 $LASTEXITCODE)" }
}
function Write-Step([string]$Text) { Write-Host "`n[$(Get-Date -Format HH:mm:ss)] $Text" }

function Wait-Servers {
  foreach ($s in $Servers.Keys) {
    $state = ''
    foreach ($i in 1..60) {
      $state = docker exec "opslab-$s" systemctl is-system-running
      if ($state -in 'running', 'degraded') { break }
      Start-Sleep -Milliseconds 500
    }
    if ($state -notin 'running', 'degraded') { throw "$s 서버의 systemd가 준비되지 않았습니다: $state" }
  }
}

function Register-Servers {
  New-Item -ItemType Directory -Force $Secrets | Out-Null
  # PowerShell 7.3부터 빈 인자를 그대로 넘긴다. 그 전에는 따옴표를 붙여야 한다
  $empty = if ($PSVersionTable.PSVersion -ge [version]'7.3') { '' } else { '""' }
  foreach ($p in $People) {
    $key = Join-Path $Secrets "$p.key"
    if (-not (Test-Path $key)) { Invoke-Checked "$p 키 만들기" { ssh-keygen -q -t ed25519 -N $empty -C $p -f $key } }
  }
  $deploy = docker exec opslab-ops opslab-enroll deploy-key
  if ($LASTEXITCODE -ne 0) { throw '배포용 키 만들기 실패' }
  $known = @()
  foreach ($s in $Servers.Keys) {
    $hostKey = docker exec "opslab-$s" opslab-enroll server $deploy
    if ($LASTEXITCODE -ne 0) { throw "$s 등록 실패" }
    Invoke-Checked "$s 호스트 키 기록" { docker exec opslab-ops opslab-enroll known $s $Servers[$s] $hostKey }
    $known += "opslab-$s $hostKey"
  }
  foreach ($p in $People) {
    $pub = (Get-Content (Join-Path $Secrets "$p.key.pub") -Raw).Trim()
    Invoke-Checked "$p 공개 키 보관" { docker exec opslab-ops opslab-enroll person $p $pub }
  }
  Write-SshConfig $known
}

# 사람이 쓰는 접속 설정: ssh -F secrets/ssh_config admin01@web
# web, app, db는 ops를 거쳐 간다. 개인 키는 PC에만 있다
function Write-SshConfig([string[]]$Known) {
  $dir = $Secrets -replace '\\', '/'
  $lines = @("Host ops web app db", "  UserKnownHostsFile `"$dir/known_hosts`"",
    "  StrictHostKeyChecking yes", "  IdentitiesOnly yes", "Host ops", "  HostName 127.0.0.1", "  Port 2222", "  HostKeyAlias opslab-ops")
  foreach ($s in 'web', 'app', 'db') { $lines += "Host $s", "  HostName $($Servers[$s])", "  HostKeyAlias opslab-$s" }
  foreach ($p in $People) {
    $lines += "Match user $p", "  IdentityFile `"$dir/$p.key`""
    $lines += "Match user $p host 10.77.0.11,10.77.0.12,10.77.0.13", "  ProxyCommand ssh -F `"$dir/ssh_config`" -W %h:%p $p@ops"
  }
  $utf8 = New-Object Text.UTF8Encoding $false
  [IO.File]::WriteAllText((Join-Path $Secrets 'known_hosts'), ($Known -join "`n") + "`n", $utf8)
  [IO.File]::WriteAllText((Join-Path $Secrets 'ssh_config'), ($lines -join "`n") + "`n", $utf8)
}

function Test-Page {
  $ca = Join-Path $Secrets 'ca.crt'
  # Windows의 curl은 사설 인증 기관의 폐기 목록을 찾지 못해 멈추므로 그 확인만 끈다
  [string[]]$extra = if ($env:OS -eq 'Windows_NT') { @('--ssl-no-revoke') } else { @() }
  $curl = if ($env:OS -eq 'Windows_NT') { 'curl.exe' } else { 'curl' }
  Invoke-Checked '점검용 페이지 확인' { & $curl -sS --fail --max-time 10 --cacert $ca @extra -H 'Accept: text/plain' https://127.0.0.1/ }
}

switch ($Command) {
  'up' {
    $start = Get-Date
    Write-Step '1. 이미지를 만들고 서버 4대를 켠다'
    Invoke-Checked '서버 켜기' { docker compose up -d --build --quiet-pull }
    Wait-Servers
    Write-Step '2. 키를 만들고 공개 키만 서버에 넣는다'
    Register-Servers
    Write-Step '3. ops에서 네 서버를 설정한다'
    Invoke-Checked 'Ansible 설치' { docker exec opslab-ops opslab-enroll controller }
    Invoke-Checked '설정 배포' { docker exec opslab-ops bash /srv/repo/ansible/deploy.sh }
    # 백업 암호와 인증 기관 인증서는 ops를 잃어도 쓸 수 있게 PC에도 둔다
    Invoke-Checked '비밀값 보관' { docker cp -q opslab-ops:/srv/ops/secrets/pc/. $Secrets }
    Write-Step '4. PC에서 점검용 페이지를 연다'
    Test-Page
    Write-Step ('구축 완료: {0:mm\:ss}' -f ((Get-Date) - $start))
  }
  'apply' { Invoke-Checked '설정 배포' { docker exec opslab-ops bash /srv/repo/ansible/deploy.sh } }
  'drift' { Invoke-Checked '설정 비교' { docker exec opslab-ops bash /srv/repo/ansible/deploy.sh --check --diff } }
  'check' {
    Test-Page
    foreach ($s in $Servers.Keys) {
      '{0,-4} {1}' -f $s, (docker exec "opslab-$s" systemctl is-system-running)
      docker exec "opslab-$s" systemctl --failed --no-legend --plain
    }
    docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' ($Servers.Keys | ForEach-Object { "opslab-$_" })
  }
  'versions' {
    $dir = Join-Path $PSScriptRoot 'versions'; New-Item -ItemType Directory -Force $dir | Out-Null
    $different = 0
    foreach ($s in $Servers.Keys) {
      $now = docker exec -e LC_ALL=C "opslab-$s" bash -c "rpm -qa --qf '%{NAME} %{VERSION}-%{RELEASE}\n' | grep -v ^gpg-pubkey | sort"
      $file = Join-Path $dir "$s.txt"
      if ($Save -or -not (Test-Path $file)) { [IO.File]::WriteAllText($file, ($now -join "`n") + "`n"); "$s 저장: $($now.Count)개"; continue }
      $diff = @(Compare-Object (Get-Content $file) $now)
      $different += $diff.Count
      "$s 패키지 $($now.Count)개, 저장된 목록과 다른 줄 $($diff.Count)개"
      $diff | ForEach-Object { '  {0} {1}' -f $(if ($_.SideIndicator -eq '=>') { '지금' } else { '목록' }), $_.InputObject }
    }
    if ($different) { exit 1 }
  }
  'test' {
    # 결과는 tests/results에 날짜별로 남긴다
    $stamp = Get-Date -Format 'yyyy-MM-dd_HHmm'
    docker exec opslab-ops python3 /srv/repo/tests/server_test.py --out /root/opslab-test.jsonl
    $code = $LASTEXITCODE
    Invoke-Checked '시험 결과 가져오기' { docker cp -q opslab-ops:/root/opslab-test.jsonl "tests/results/${stamp}_server.jsonl" }
    & (Join-Path $PSScriptRoot 'tests/pc_test.ps1') -Out (Join-Path $PSScriptRoot "tests/results/${stamp}_pc.jsonl")
    if ($code -or $LASTEXITCODE) { exit 1 }
  }
  'detect' {
    $stamp = Get-Date -Format 'yyyy-MM-dd_HHmm'
    docker exec opslab-ops python3 /srv/repo/tests/detect_test.py --out /root/opslab-detect.jsonl
    $code = $LASTEXITCODE
    Invoke-Checked '시험 결과 가져오기' { docker cp -q opslab-ops:/root/opslab-detect.jsonl "tests/results/${stamp}_detect.jsonl" }
    exit $code
  }
  'recover-db' {
    Write-Step '1. 빈 db 서버를 켜고 등록한다'
    Invoke-Checked '점검용 페이지 멈추기' { docker exec opslab-app systemctl stop opslab-app }
    Invoke-Checked '서버 켜기' { docker compose up -d --no-build db }
    Wait-Servers
    Register-Servers
    # 빈 DB가 최신 백업으로 올라가지 않게, 백업 설정은 되살린 다음에 배포한다
    Write-Step '2. db를 설정한다(백업 제외)'
    Invoke-Checked '설정 배포' { docker exec opslab-ops bash /srv/repo/ansible/deploy.sh --limit db --skip-tags backup }
    Write-Step '3. 백업과 변경 기록으로 되살린다'
    Invoke-Checked 'DB 되살리기' { docker exec opslab-ops opslab-db-restore from-backup }
    Invoke-Checked '점검용 페이지 켜기' { docker exec opslab-app systemctl start opslab-app }
    Test-Page
    Write-Step '4. 나머지 설정을 배포하고 새 백업을 받는다'
    Invoke-Checked '설정 배포' { docker exec opslab-ops bash /srv/repo/ansible/deploy.sh }
    Write-Step '복구 완료'
  }
  'daily' { docker exec opslab-ops python3 -B /srv/repo/tests/daily_check.py; exit $LASTEXITCODE }
  'update' { Invoke-Checked '업데이트' { docker exec -e ANSIBLE_CONFIG=/srv/repo/ansible/ansible.cfg -e LC_ALL=C.UTF-8 opslab-ops flock -w 900 /run/opslab-deploy.lock ansible-playbook /srv/repo/ansible/update.yml } }
  'down' { Invoke-Checked '서버 끄기' { docker compose stop } }
  'start' { Invoke-Checked '서버 켜기' { docker compose start }; Wait-Servers }
  'destroy' {
    if (-not $Force) { throw '서버와 DB, 로그, 백업이 모두 지워집니다. 정말 지우려면 -Force를 붙이세요.' }
    # compose 프로젝트 opslab에 속한 것만 지운다
    Invoke-Checked '모두 지우기' { docker compose down --volumes }
  }
}
