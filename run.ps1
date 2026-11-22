# Запуск «Домового».
#   .\run.ps1 all     — всё одной командой: сборка базы (если её ещё нет) + сборка интерфейса (если устарел) + запуск
#   .\run.ps1 build   — сгенерировать город, пересчитать всё, собрать отчёт о качестве
#   .\run.ps1 api     — API и собранный интерфейс на http://127.0.0.1:8000
#   .\run.ps1 web     — интерфейс в режиме разработки на http://127.0.0.1:5173 (API запускается отдельно)
#   .\run.ps1 webbuild — пересобрать интерфейс в web\dist
#   .\run.ps1 test    — тесты
# Параметры: -data data\demo (папка с базой), -seed 11, -port 8000
param([string]$cmd = "all", [int]$seed = 11, [string]$data = "data\demo", [int]$port = 8000)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONPATH = "core;."
$env:PYTHONUTF8 = "1"
if ([System.IO.Path]::IsPathRooted($data)) { $dataPath = $data } else { $dataPath = Join-Path $PSScriptRoot $data }
$env:DOMOVOY_DATA = $dataPath

function Check([string]$what) {
    if ($LASTEXITCODE -ne 0) { Write-Host "$what — ошибка (код $LASTEXITCODE)" -ForegroundColor Red; exit 1 }
}
function Build {
    uv run python -m domovoy.build --seed $seed --out $data
    Check "Сборка базы"
}
function WebStale {
    $index = Join-Path $PSScriptRoot "web\dist\index.html"
    if (-not (Test-Path $index)) { return $true }
    $built = (Get-Item $index).LastWriteTimeUtc
    $src = @(Get-ChildItem (Join-Path $PSScriptRoot "web\src") -Recurse -File)
    $src += Get-Item (Join-Path $PSScriptRoot "web\index.html"), (Join-Path $PSScriptRoot "web\package.json"), (Join-Path $PSScriptRoot "web\vite.config.ts")
    return [bool]($src | Where-Object { $_.LastWriteTimeUtc -gt $built } | Select-Object -First 1)
}
function WebBuild {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        if (Test-Path "web\dist\index.html") {
            Write-Host "npm не найден — используется уже собранный интерфейс из web\dist" -ForegroundColor Yellow
            return
        }
        Write-Host "npm не найден, а интерфейс не собран: установите Node.js" -ForegroundColor Red; exit 1
    }
    Push-Location web
    try {
        if (-not (Test-Path node_modules)) { npm install; Check "npm install" }
        npm run build
        Check "Сборка интерфейса"
    } finally { Pop-Location }
}
function Api {
    if (-not (Test-Path (Join-Path $dataPath "domovoy.db"))) {
        Write-Host "Нет базы $dataPath\domovoy.db — сначала .\run.ps1 build" -ForegroundColor Red; exit 1
    }
    $busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($busy) {
        Write-Host "Порт $port уже занят (процесс $($busy[0].OwningProcess)). Остановите его или запустите с -port 8001" -ForegroundColor Red; exit 1
    }
    Write-Host ""
    Write-Host "  Домовой: http://127.0.0.1:$port   (данные: $dataPath; остановить — Ctrl+C)" -ForegroundColor Green
    Write-Host ""
    uv run uvicorn api.app:app_factory --factory --host 127.0.0.1 --port $port --log-level warning
}

switch ($cmd) {
    "build"    { Build }
    "api"      { Api }
    "web"      { Push-Location web; try { if (-not (Test-Path node_modules)) { npm install }; npm run dev } finally { Pop-Location } }
    "webbuild" { WebBuild }
    "test"     { uv run pytest }
    "all"      {
        if (-not (Test-Path (Join-Path $dataPath "domovoy.db"))) { Build }
        if (WebStale) { WebBuild }
        Api
    }
    default    { Write-Host "Команды: all | build | api | web | webbuild | test" }
}
