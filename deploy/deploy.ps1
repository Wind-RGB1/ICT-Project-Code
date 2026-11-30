# Windows -> ECS one-click deploy.
# ASCII-only on purpose, so it runs in both PowerShell 5.1 and 7 without mojibake.
#
# Usage:
#   cd 智慧养老-工程开工包
#   .\deploy\deploy.ps1 -EcsHost 1.2.3.4
#   .\deploy\deploy.ps1 -EcsHost 1.2.3.4 -KeyPath C:\keys\my.pem
#
param(
    [Parameter(Mandatory = $true)][string]$EcsHost,
    [string]$User = "root",
    [string]$KeyPath = "",
    [string]$RemoteDir = "/opt/elder-care"
)

$ErrorActionPreference = "Stop"

$kit = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $kit "backend\main.py"))) {
    throw "Cannot find package root from $PSScriptRoot"
}

# Windows 上编辑过的 .sh 可能是 CRLF，传到 Linux 会让 bash 报 `\r: command not found`。
# 打包前强制转 LF（幂等，只改换行符）。
Write-Host "==> normalizing line endings (*.sh -> LF)" -ForegroundColor Cyan
$fixed = 0
Get-ChildItem $kit -Recurse -Filter *.sh -File | ForEach-Object {
    $text = [System.IO.File]::ReadAllText($_.FullName)
    $lf = $text -replace "`r`n", "`n"
    if ($lf -ne $text) {
        [System.IO.File]::WriteAllText($_.FullName, $lf, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "    fixed $($_.Name)"
        $fixed++
    }
}
if ($fixed -eq 0) { Write-Host "    all LF already" }

$sshArgs = @()
if ($KeyPath) { $sshArgs = @("-i", $KeyPath) }

$target = "$User@$EcsHost"
$tarball = Join-Path $env:TEMP "elder-care-deploy.tgz"

Write-Host "==> packing package" -ForegroundColor Cyan
Push-Location $kit
try {
    tar --exclude=.venv --exclude=__pycache__ --exclude=.git --exclude=node_modules `
        -czf $tarball .
} finally {
    Pop-Location
}
Write-Host "    $(Get-Item $tarball).Length bytes -> $tarball"

Write-Host "==> uploading to $target`:$RemoteDir" -ForegroundColor Cyan
& ssh @sshArgs $target "mkdir -p $RemoteDir"
if ($LASTEXITCODE -ne 0) { throw "ssh failed: check IP / password / key" }

$remoteTarball = "$RemoteDir/_deploy.tgz"
$localUnix = $tarball -replace '\\', '/'
& scp @sshArgs $localUnix "${target}:$remoteTarball"
if ($LASTEXITCODE -ne 0) { throw "scp failed" }

Write-Host "==> ECS 开箱自检（不通过会停下）" -ForegroundColor Cyan
& ssh @sshArgs $target "tar -xzf $remoteTarball -C $RemoteDir && rm -f $remoteTarball && bash $RemoteDir/deploy/precheck_ecs.sh"
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "Precheck FAILED: 上面 [FAIL] 行说明这台 ECS 不满足要求（多半是架构或系统版本开错）。" -ForegroundColor Red
    throw "precheck failed"
}

Write-Host "==> running bootstrap on ECS" -ForegroundColor Cyan
& ssh @sshArgs $target "bash $RemoteDir/deploy/bootstrap_ecs.sh"

Write-Host ""
Write-Host "Done. Next steps:" -ForegroundColor Green
Write-Host "  1) ssh $target 'vi /etc/elder-care.env'     # fill RDS/DCS internal addresses"
Write-Host "  2) ssh $target 'bash $RemoteDir/deploy/init_db.sh'"
Write-Host "  3) open http://$EcsHost/docs"
