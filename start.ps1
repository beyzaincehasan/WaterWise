# ==============================================================================
# WaterWise - Tek komutla başlatma betiği (start.ps1)
#
# 1. Cloudflare Tunnel'ı açar ve yeni public adresi alır (http2: QUIC engelli ağlarda da hızlı bağlanır)
# 2. backend/.env içindeki APP_BASE_URL ve CORS_ORIGINS değerlerini bu adrese günceller
# 3. Backend (8000) ve frontend (5173) sunucularını başlatır
# Ctrl+C ile çıkıldığında üç süreci de birlikte kapatır.
#
# Kullanım:
#   powershell -ExecutionPolicy Bypass -File .\start.ps1          # tünel ile (uzaktan erişim)
#   powershell -ExecutionPolicy Bypass -File .\start.ps1 -Local   # tünelsiz, sadece bu bilgisayar
# ==============================================================================
param(
    [switch]$Local
)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$LogDir = Join-Path $Root '.run-logs'
$EnvFile = Join-Path $Root 'backend\.env'
$Python = Join-Path $Root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { $Python = Join-Path $Root 'venv\Scripts\python.exe' }
$FrontendPort = 5173
$BackendPort = 8001

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

if (-not (Test-Path $Python)) { throw "Python sanal ortamı bulunamadı: $Python" }
if (-not (Test-Path $EnvFile)) { throw "backend\.env bulunamadı. backend\.env.example dosyasını kopyalayarak oluşturun." }

# Önceki çalıştırmadan kalan süreçler portları tutuyorsa uyar
foreach ($port in @($BackendPort, $FrontendPort)) {
    $busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($busy) {
        $pids = ($busy.OwningProcess | Sort-Object -Unique) -join ', '
        throw "Port $port kullanımda (PID: $pids). Önceki çalıştırmayı kapatın ya da: taskkill /T /F /PID <pid>"
    }
}

function Set-EnvValue([string[]]$Lines, [string]$Key, [string]$Value) {
    $found = $false
    $out = foreach ($line in $Lines) {
        if ($line -match "^\s*$Key=") { $found = $true; "$Key=$Value" } else { $line }
    }
    if (-not $found) { $out += "$Key=$Value" }
    return , $out
}

$procs = @()

try {
    # --- 1. Tünel ---------------------------------------------------------------
    if ($Local) {
        $PublicUrl = "http://localhost:$FrontendPort"
    }
    else {
        $cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
        if (-not $cloudflared) { $cloudflared = 'C:\Program Files (x86)\cloudflared\cloudflared.exe' }
        if (-not (Test-Path $cloudflared)) { throw "cloudflared bulunamadı. Kurulum: winget install Cloudflare.cloudflared" }

        $tunnelLog = Join-Path $LogDir 'tunnel.log'
        Remove-Item $tunnelLog -ErrorAction SilentlyContinue
        Write-Host '[*] Cloudflare Tunnel açılıyor...'
        $procs += Start-Process -FilePath $cloudflared -PassThru -WindowStyle Hidden `
            -ArgumentList "tunnel --no-autoupdate --protocol http2 --url http://localhost:$FrontendPort" `
            -RedirectStandardError $tunnelLog -RedirectStandardOutput (Join-Path $LogDir 'tunnel.out.log')

        $PublicUrl = $null
        for ($i = 0; $i -lt 60 -and -not $PublicUrl; $i++) {
            Start-Sleep -Seconds 1
            if ($procs[0].HasExited) { throw "Tünel açılamadı (internet bağlantısını kontrol edip tekrar deneyin). Ayrıntı: $tunnelLog" }
            if (Test-Path $tunnelLog) {
                # api.trycloudflare.com hata mesajlarında geçer, tünel adresi değildir
                $m = Select-String -Path $tunnelLog -Pattern 'https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com' | Select-Object -First 1
                if ($m) { $PublicUrl = $m.Matches[0].Value }
            }
        }
        if (-not $PublicUrl) { throw "Tünel adresi 60 sn içinde alınamadı. Ayrıntı: $tunnelLog" }
    }

    # --- 2. backend/.env güncelle ----------------------------------------------
    $lines = Get-Content -Path $EnvFile -Encoding UTF8
    $lines = Set-EnvValue $lines 'APP_BASE_URL' $PublicUrl
    $lines = Set-EnvValue $lines 'CORS_ORIGINS' "http://localhost:$FrontendPort,http://localhost:3000,$PublicUrl"
    [System.IO.File]::WriteAllLines($EnvFile, $lines, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "[*] backend\.env güncellendi: APP_BASE_URL=$PublicUrl"

    # --- 3. Backend ve frontend --------------------------------------------------
    Write-Host '[*] Backend başlatılıyor...'
    $procs += Start-Process -FilePath $Python -PassThru -WindowStyle Hidden -WorkingDirectory $Root `
        -ArgumentList "-m uvicorn backend.app.main:app --host 0.0.0.0 --port $BackendPort" `
        -RedirectStandardError (Join-Path $LogDir 'backend.log') -RedirectStandardOutput (Join-Path $LogDir 'backend.out.log')

    Write-Host '[*] Frontend başlatılıyor...'
    $procs += Start-Process -FilePath 'npm.cmd' -PassThru -WindowStyle Hidden -WorkingDirectory (Join-Path $Root 'frontend') `
        -ArgumentList "run dev -- --host 0.0.0.0 --port $FrontendPort --strictPort" `
        -RedirectStandardError (Join-Path $LogDir 'frontend.err.log') -RedirectStandardOutput (Join-Path $LogDir 'frontend.log')

    # Frontend proxy üzerinden backend /health yanıt verene kadar bekle
    $ready = $false
    for ($i = 0; $i -lt 60 -and -not $ready; $i++) {
        Start-Sleep -Seconds 1
        if ($procs | Where-Object { $_.HasExited }) { throw "Bir süreç başlarken kapandı. Loglar: $LogDir" }
        try {
            Invoke-WebRequest -Uri "http://127.0.0.1:$FrontendPort/health" -UseBasicParsing -TimeoutSec 5 | Out-Null
            $ready = $true
        }
        catch {}
    }
    if (-not $ready) { throw "Sunucular 60 sn içinde hazır olmadı. Loglar: $LogDir" }

    Write-Host ''
    Write-Host '=================================================================' -ForegroundColor Green
    Write-Host " WaterWise çalışıyor: $PublicUrl" -ForegroundColor Green
    Write-Host " Bu bilgisayardan:   http://localhost:$FrontendPort" -ForegroundColor Green
    Write-Host " Mail linkleri bu adrese yönlendirilecek." -ForegroundColor Green
    Write-Host " Durdurmak için Ctrl+C. Loglar: $LogDir" -ForegroundColor Green
    Write-Host '=================================================================' -ForegroundColor Green

    while ($true) {
        Start-Sleep -Seconds 2
        $dead = $procs | Where-Object { $_.HasExited }
        if ($dead) { throw "Bir süreç beklenmedik şekilde kapandı. Loglar: $LogDir" }
    }
}
catch {
    Write-Host "[!] $($_.Exception.Message)" -ForegroundColor Red
}
finally {
    Write-Host '[*] Kapatılıyor...'
    foreach ($p in $procs) {
        # /T: npm'in başlattığı vite gibi alt süreçleri de kapatır
        cmd /c "taskkill /T /F /PID $($p.Id) >nul 2>&1"
    }
}
