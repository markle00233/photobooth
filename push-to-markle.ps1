# Push photobooth to GitHub account markle00233 (NOT francis)
# Run in PowerShell: .\push-to-markle.ps1

$env:Path = "C:\Program Files\Git\cmd;C:\Program Files\GitHub CLI;" + $env:Path
Set-Location $PSScriptRoot

Write-Host "=== Step 1: Login GitHub as markle00233 ===" -ForegroundColor Cyan
Write-Host "Chon: GitHub.com -> HTTPS -> Login with a web browser"
Write-Host "Dang nhap bang tai khoan markle00233 (Hoangtum), KHONG dung francis`n"
gh auth login

Write-Host "`n=== Step 2: Tao repo (neu chua co) ===" -ForegroundColor Cyan
gh repo create markle00233/photobooth --public --source=. --remote=origin --push=false 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Repo co the da ton tai — tiep tuc push..."
}

Write-Host "`n=== Step 3: Push code ===" -ForegroundColor Cyan
git push -u origin master

if ($LASTEXITCODE -eq 0) {
    Write-Host "`nDone! Repo: https://github.com/markle00233/photobooth" -ForegroundColor Green
} else {
    Write-Host "`nPush that bai — kiem tra da login dung markle00233 chua." -ForegroundColor Red
}
