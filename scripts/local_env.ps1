<#
  Local dev stack WITHOUT Docker and WITHOUT admin rights.
  Portable MySQL 8.0.29 on 127.0.0.1:3307  (user elder / elder123, db elder_care)
  Portable Redis 5.0.14 on 127.0.0.1:6379

  Usage:
      .\scripts\local_env.ps1 start
      .\scripts\local_env.ps1 status
      .\scripts\local_env.ps1 stop

  Binaries live in ..\..\tools\ (workspace root, NOT committed to git).
  This is for local development only; the demo uses Huawei Cloud RDS + DCS.
#>
param(
    [ValidateSet("start", "stop", "status")][string]$Action = "start"
)
$ErrorActionPreference = "Stop"

$kit       = Split-Path -Parent $PSScriptRoot
$tools     = Join-Path (Split-Path -Parent $kit) "tools"
$mysqlBase = Join-Path $tools "mysql"
$mysqlData = Join-Path $tools "mysql-data"
$mysqlPort = 3307
$redisDir  = Join-Path $tools "redis"
$redisPort = 6379

function Test-Port([int]$Port) {
    Test-NetConnection -ComputerName 127.0.0.1 -Port $Port -InformationLevel Quiet -WarningAction SilentlyContinue
}

function Start-MySql {
    if (Test-Port $mysqlPort) {
        Write-Host ("MySQL :{0}  already running" -f $mysqlPort) -ForegroundColor DarkGray
        return
    }
    $exe = Join-Path $mysqlBase "bin\mysqld.exe"
    if (-not (Test-Path $exe)) {
        Write-Host ("MySQL binaries missing: {0}" -f $exe) -ForegroundColor Red
        return
    }
    $log = Join-Path $tools "mysql-error.log"
    Start-Process -FilePath $exe -ArgumentList @(
        "--basedir=$mysqlBase",
        "--datadir=$mysqlData",
        "--port=$mysqlPort",
        "--bind-address=127.0.0.1",
        "--mysqlx=OFF",
        "--log-error=$log"
    ) -WindowStyle Hidden
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 500
        if (Test-Port $mysqlPort) {
            Write-Host ("MySQL : {0}  started" -f $mysqlPort) -ForegroundColor Green
            return
        }
    }
    Write-Host ("MySQL failed to start, see {0}" -f $log) -ForegroundColor Red
}

function Start-Redis {
    if (Test-Port $redisPort) {
        Write-Host ("Redis :{0}  already running" -f $redisPort) -ForegroundColor DarkGray
        return
    }
    $exe = Join-Path $redisDir "redis-server.exe"
    if (-not (Test-Path $exe)) {
        Write-Host ("Redis binaries missing: {0}" -f $exe) -ForegroundColor Red
        return
    }
    Start-Process -FilePath $exe -ArgumentList @("--port", "$redisPort") -WorkingDirectory $redisDir -WindowStyle Hidden
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 300
        if (Test-Port $redisPort) {
            Write-Host ("Redis : {0}  started" -f $redisPort) -ForegroundColor Green
            return
        }
    }
    Write-Host "Redis failed to start" -ForegroundColor Red
}

function Stop-MySql {
    $admin = Join-Path $mysqlBase "bin\mysqladmin.exe"
    if (Test-Path $admin) {
        & $admin -h 127.0.0.1 -P $mysqlPort -u root shutdown 2>$null
    }
    Write-Host ("MySQL : {0}  stopped" -f $mysqlPort)
}

function Stop-Redis {
    $cli = Join-Path $redisDir "redis-cli.exe"
    if (Test-Path $cli) {
        & $cli -p $redisPort shutdown 2>$null
    }
    Write-Host ("Redis : {0}  stopped" -f $redisPort)
}

switch ($Action) {
    "start" {
        Start-MySql
        Start-Redis
        Write-Host ""
        Write-Host "Backend env for this local stack:" -ForegroundColor Cyan
        Write-Host "  `$env:MYSQL_HOST='127.0.0.1'; `$env:MYSQL_PORT='3307'; `$env:MYSQL_USER='elder'; `$env:MYSQL_PASSWORD='elder123'; `$env:MYSQL_DB='elder_care'"
        Write-Host "  `$env:REDIS_HOST='127.0.0.1'; `$env:REDIS_PORT='6379'"
        Write-Host ""
        Write-Host "Then:  uvicorn main:app --host 127.0.0.1 --port 8000"
    }
    "stop" {
        Stop-MySql
        Stop-Redis
    }
    "status" {
        $m = Test-Port $mysqlPort
        $r = Test-Port $redisPort
        if ($m) { Write-Host ("MySQL : {0}  RUNNING" -f $mysqlPort) -ForegroundColor Green }
        else { Write-Host ("MySQL : {0}  STOPPED" -f $mysqlPort) -ForegroundColor Yellow }
        if ($r) { Write-Host ("Redis : {0}  RUNNING" -f $redisPort) -ForegroundColor Green }
        else { Write-Host ("Redis : {0}  STOPPED" -f $redisPort) -ForegroundColor Yellow }
    }
}
