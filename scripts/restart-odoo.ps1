# Restart Odoo 19 Docker Environment
# This script restarts the Odoo 19 development environment

$ErrorActionPreference = "Stop"

Write-Host "Restarting Odoo 19 Docker environment..." -ForegroundColor Yellow

# Navigate to project root
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

# Restart the containers
docker-compose restart

Write-Host "Odoo 19 environment restarted." -ForegroundColor Green
Write-Host "Access Odoo at: http://localhost:8069" -ForegroundColor Cyan
