# View Odoo 19 Docker Logs
# This script shows the logs from the Odoo container

$ErrorActionPreference = "Stop"

Write-Host "Showing Odoo 19 logs (Ctrl+C to exit)..." -ForegroundColor Yellow

# Navigate to project root
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

# Show logs
docker-compose logs -f odoo
