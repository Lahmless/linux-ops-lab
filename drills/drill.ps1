# Copyright (c) 2026 Jong Seo Im. All rights reserved.
# 장애 훈련을 실행한다. 컨테이너를 지우거나 끄는 DR-08, DR-09는 PC에서만 할 수 있어 여기서 맡는다.
#   .\drills\drill.ps1 DR-01 -Rounds 3
#   .\drills\drill.ps1 all -Rounds 3
param([Parameter(Mandatory)][string[]]$Drill, [int]$Rounds = 3, [int]$First = 1)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
[Console]::OutputEncoding = [Text.Encoding]::UTF8
if ($Drill -eq 'all') { $Drill = 1..10 | ForEach-Object { 'DR-{0:00}' -f $_ } }

function Get-Epoch { [string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0:F3}', ([DateTime]::UtcNow - [DateTime]'1970-01-01').TotalSeconds) }

# DR-08에서 지우는 것은 이 프로젝트의 표식이 붙은 opslab-db와 그 데이터 볼륨뿐이다
function Remove-DbServer {
  $container = docker inspect opslab-db --format '{{index .Config.Labels \"opslab.project\"}}'
  $volume = docker volume inspect opslab-db-data --format '{{index .Labels \"opslab.project\"}}'
  if ($container -ne 'linux-ops-lab' -or $volume -ne 'linux-ops-lab') { throw "표식이 다릅니다. 지우지 않습니다: '$container' '$volume'" }
  docker rm -f opslab-db | Out-Null
  $script:FaultTime = Get-Epoch
  docker volume rm opslab-db-data | Out-Null
  if ($LASTEXITCODE -ne 0) { throw '데이터 볼륨을 지우지 못했습니다.' }
}

function Invoke-HostDrill([string]$Name, [int]$Round) {
  $info = New-Object Diagnostics.ProcessStartInfo 'docker', "exec -i opslab-ops python3 -u /srv/repo/drills/drill.py $Name --round $Round --host"
  $info.UseShellExecute = $false; $info.RedirectStandardInput = $true; $info.RedirectStandardOutput = $true
  $info.StandardOutputEncoding = [Text.Encoding]::UTF8
  $p = [Diagnostics.Process]::Start($info)
  while ($null -ne ($line = $p.StandardOutput.ReadLine())) {
    $line
    if ($line -like '준비됨*') {
      if ($Name -eq 'DR-08') { Remove-DbServer } else {
        docker kill opslab-db | Out-Null
        $script:FaultTime = Get-Epoch
        docker start opslab-db | Out-Null
      }
      $p.StandardInput.WriteLine($script:FaultTime)
    } elseif ($line -eq '복구 시작') {
      $result = & (Join-Path (Get-Location) 'lab.ps1') recover-db | Where-Object { $_ -match '되살린 기록|전체 백업 위치' }
      # 한글이 깨지지 않게 숫자와 시각만 넘긴다
      $p.StandardInput.WriteLine((($result -join ' ') -replace '[^\x20-\x7e]', ' '))
      $result
    }
  }
  $p.WaitForExit()
  if ($p.ExitCode) { throw "$Name ${Round}회 실패" }
}

foreach ($name in $Drill) {
  foreach ($round in $First..($First + $Rounds - 1)) {
    if ($name -in 'DR-08', 'DR-09') { Invoke-HostDrill $name $round; continue }
    docker exec opslab-ops python3 -u /srv/repo/drills/drill.py $name --round $round
    if ($LASTEXITCODE) { throw "$name ${round}회 실패" }
  }
}
docker cp -q opslab-ops:/srv/ops/drills/results.jsonl drills/results.jsonl
