# Copyright (c) 2026 Jong Seo Im. All rights reserved.
# PC에서만 할 수 있는 시험: PC에서 들어가는 접속, 사람 계정의 SSH, 계정 막기, 저장소의 비밀값, 자원.
# lab.ps1 test가 부른다.
param([string]$Out)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
Set-Location $root
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$config = Join-Path $root 'secrets/ssh_config'
$rows = New-Object Collections.ArrayList

function Add-Result([string]$Id, [string]$Server, [string]$Title, [bool]$Pass, $Detail) {
  [void]$rows.Add([ordered]@{ id = $Id; server = $Server; title = $Title; pass = $Pass; detail = "$Detail" })
}
function Test-Port([string]$Address, [int]$Port) {
  $client = New-Object Net.Sockets.TcpClient
  try { return ($client.ConnectAsync($Address, $Port).Wait(2000) -and $client.Connected) } catch { return $false } finally { $client.Close() }
}
# ssh의 안내문은 stderr로 나온다. PowerShell 5.1이 이것을 오류로 다루지 않게 cmd를 거친다
function Invoke-Ssh([string]$Target, [string]$Command) {
  $text = cmd /c "ssh -F `"$config`" -o BatchMode=yes -o ConnectTimeout=10 $Target `"$Command`" 2>&1"
  return @{ Code = $LASTEXITCODE; Text = ($text -join ' ') }
}

# PC에서 들어가는 접속(NFR-04)
foreach ($port in 443, 80, 2222, 3000) { $open = Test-Port '127.0.0.1' $port; Add-Result 'N-PC' 'PC' "PC → 127.0.0.1:$port 열림" $open $open }
$published = @(docker ps --filter label=com.docker.compose.project=opslab --format '{{.Ports}}' | ForEach-Object { $_ -split ', ' } | Where-Object { $_ -match '->' } | Sort-Object)
$wanted = '127.0.0.1:2222->22/tcp 127.0.0.1:3000->3000/tcp 127.0.0.1:443->443/tcp 127.0.0.1:80->80/tcp'
Add-Result 'NFR-04' 'PC' 'Docker가 127.0.0.1에만 네 포트를 엶' (($published -join ' ') -eq $wanted) ($published -join ' ')
$lan = @([Net.Dns]::GetHostAddresses([Net.Dns]::GetHostName()) | Where-Object { $_.AddressFamily -eq 'InterNetwork' } | ForEach-Object { $_.IPAddressToString })
$openLan = @(foreach ($a in $lan) { foreach ($port in 443, 80, 2222, 3000) { if (Test-Port $a $port) { $port } } })
Add-Result 'NFR-04' 'PC' 'PC의 바깥쪽 주소로는 열리지 않음' ($lan.Count -gt 0 -and $openLan.Count -eq 0) "주소 $($lan.Count)개, 열린 포트 $($openLan.Count)개"
$direct = @(foreach ($h in 10..13) { foreach ($port in 22, 80, 443, 3306, 8080, 9090) { if (Test-Port "10.77.0.$h" $port) { "10.77.0.${h}:$port" } } })
Add-Result 'N-PC' 'PC' '서버 주소로 바로 접속할 수 없음' ($direct.Count -eq 0) ($direct -join ' ')

# 사람 계정의 SSH(FR-04, FR-06)
foreach ($user in 'admin01', 'oper01') {
  foreach ($s in 'ops', 'web', 'app', 'db') { $r = Invoke-Ssh "$user@$s" 'id -un'; Add-Result 'P-20' $s "$user 키로 접속" ($r.Text -match "$user$") $r.Text }
}
$r = Invoke-Ssh 'view01@ops' 'id -un'; Add-Result 'P-20' 'ops' 'view01 키로 접속' ($r.Text -match 'view01$') $r.Text
$r = Invoke-Ssh 'view01@web' 'id -un'; Add-Result 'P-20' 'web' 'view01은 web에 접속할 수 없음' ($r.Code -ne 0 -and $r.Text -match 'Permission denied') $r.Text

# 퇴사자 계정 막기(FR-05). oper01이 web에 접속해 있는 동안 막는다
$session = Start-Process ssh -ArgumentList "-F `"$config`" -o BatchMode=yes oper01@web `"sleep 300`"" -PassThru -WindowStyle Hidden
Start-Sleep 4
$before = docker exec opslab-web pgrep -c -u oper01 sleep
$deploy = "cd /srv/repo/ansible && sed 's/\(name: oper01.*state: \)active/\1disabled/' group_vars/all/people.yml > /run/people.yml && bash deploy.sh --tags accounts -e @/run/people.yml; rm -f /run/people.yml"
docker exec opslab-ops bash -c $deploy | Out-Null
$disabled = $LASTEXITCODE
$ended = $session.WaitForExit(15000)
Add-Result 'FR-05' 'web' '열려 있던 접속이 끊김' ($before -eq '1' -and $ended) "막기 전 접속 $before, 끊김 $ended"
foreach ($s in 'ops', 'web', 'app', 'db') {
  # ops에서도 막혔으므로 다른 서버는 deploy가 아닌 다른 길이 없다. 서버마다 계정 상태까지 함께 본다
  $state = docker exec "opslab-$s" bash -c 'test ! -e /home/oper01/.ssh/authorized_keys && getent passwd oper01 | cut -d: -f7; pgrep -c -u oper01'
  Add-Result 'FR-05' $s '계정이 막힘(키 없음, 셸 없음, 남은 프로세스 0)' (($state -join ' ') -eq '/sbin/nologin 0') ($state -join ' ')
}
$r = Invoke-Ssh 'oper01@ops' 'id -un'; Add-Result 'FR-05' 'ops' '막은 계정의 새 접속 거부' ($disabled -eq 0 -and $r.Code -ne 0 -and $r.Text -match 'Permission denied') $r.Text
docker exec opslab-ops bash /srv/repo/ansible/deploy.sh --tags accounts | Out-Null
foreach ($s in 'ops', 'web', 'app', 'db') { $r = Invoke-Ssh "oper01@$s" 'id -un'; Add-Result 'FR-05' $s '다시 풀면 접속됨' ($r.Text -match 'oper01$') $r.Text }

# 자원(NFR-02)
$total = 0
foreach ($s in 'ops', 'web', 'app', 'db') { $total += [int64](docker exec "opslab-$s" cat /sys/fs/cgroup/memory.current) }
Add-Result 'NFR-02' 'PC' '서버 4대의 메모리 합이 4GB 이하' ($total -gt 0 -and $total -le 4GB) ('{0:N0}MB' -f ($total / 1MB))

# 저장소와 커밋 이력에 비밀값이 없음(NFR-03). 값은 출력하지 않는다
$history = Join-Path ([IO.Path]::GetTempPath()) "opslab-history-$PID.txt"
cmd /c "git log --all -p --no-color > `"$history`""
$text = [IO.File]::ReadAllText($history) + (git grep -h '' | Out-String)
Remove-Item $history
$values = @(docker exec opslab-ops bash -c "cut -d' ' -f1 /srv/ops/secrets/* 2>/dev/null; for f in /srv/ops/pki/ca.key /srv/ops/ssh/deploy; do sed -n 2p `$f; done") + @(Get-ChildItem secrets -Filter '*.key' | ForEach-Object { (Get-Content $_.FullName)[2] })
$values = @($values | Where-Object { $_.Length -ge 12 })
$leaked = @($values | Where-Object { $text.Contains($_) }).Count
Add-Result 'NFR-03' 'PC' '실제 암호와 키가 저장소와 이력에 없음' ($values.Count -ge 15 -and $leaked -eq 0) "비교한 값 $($values.Count)개, 발견 ${leaked}개"
$patterns = @([regex]::Matches($text, '(?m)^.?-----BEGIN [A-Z ]*PRIVATE KEY-----')).Count
Add-Result 'NFR-03' 'PC' '개인 키 형식의 글이 저장소와 이력에 없음' ($patterns -eq 0) "발견 ${patterns}개"
$tracked = @(git ls-files secrets).Count
Add-Result 'NFR-03' 'PC' 'secrets 폴더는 저장소에서 제외' ($tracked -eq 0) "${tracked}개"

$failed = @($rows | Where-Object { -not $_.pass })
$failed | ForEach-Object { "실패 $($_.id) $($_.server) $($_.title)`n     $($_.detail)" }
"통과 $($rows.Count - $failed.Count) / 전체 $($rows.Count), 실패 $($failed.Count)"
if ($Out) { [IO.File]::WriteAllText($Out, (($rows | ForEach-Object { $_ | ConvertTo-Json -Compress }) -join "`n") + "`n") }
if ($failed.Count) { exit 1 }
