# Shareable zip (no secrets, no local DB, no .venv)
$Root = Split-Path -Parent $PSScriptRoot
$Out = Join-Path (Split-Path -Parent $Root) "yellampalli-cricket-auction-2027-FOR-FRIEND.zip"
$Stage = Join-Path $env:TEMP "ypl-auction-share-$(Get-Random)"
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
New-Item -ItemType Directory -Path $Stage | Out-Null
$exclude = @('.venv', 'data', '.git', '__pycache__', '*.pyc', '.env', 'credentials.local.md')
robocopy $Root $Stage /E /XD .venv data .git __pycache__ /XF credentials.local.md *.pyc .env /NFL /NDL /NJH /NJS /nc /ns /np | Out-Null
if (Test-Path $Out) { Remove-Item $Out -Force }
Compress-Archive -Path "$Stage\*" -DestinationPath $Out -Force
Remove-Item $Stage -Recurse -Force
Write-Host "Created: $Out"