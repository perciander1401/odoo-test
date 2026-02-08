Start-Sleep 10
try {
    $r = Invoke-WebRequest -Uri 'http://localhost:8069/web' -UseBasicParsing -TimeoutSec 10
    Write-Host "Odoo is UP - Status: $($r.StatusCode)"
} catch {
    Write-Host "Odoo not ready: $($_.Exception.Message)"
}
