# Chạy frame picker (mở trình duyệt sau khi server sẵn sàng)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Resolve-Path (Join-Path $here "..\..")
$photos = Join-Path $env:USERPROFILE "Pictures\2026_05_29"

Set-Location $repo
if (-not (Test-Path $photos)) {
    New-Item -ItemType Directory -Path $photos -Force | Out-Null
}

$url = "http://127.0.0.1:8765/"
Start-Process $url
python "$here\server.py" --photos $photos --frames "$repo\pibooth\frame"
