# Stop Odoo 19 Docker Environment
# This script stops the Odoo 19 development environment

$ErrorActionPreference = "Stop"

Write-Host "Stopping Odoo 19 Docker environment..." -ForegroundColor Yellow

# Navigate to project root
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

# Stop the containers
docker-compose down

Write-Host "Odoo 19 environment stopped." -ForegroundColor Green
