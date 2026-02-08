# Start Odoo 19 Docker Environment
# This script starts the Odoo 19 development environment using Docker Compose

$ErrorActionPreference = "Stop"

Write-Host "Starting Odoo 19 Docker environment..." -ForegroundColor Green

# Navigate to project root
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

# Check if Docker is running
try {
    docker info | Out-Null
    Write-Host "Docker is running." -ForegroundColor Green
} catch {
    Write-Host "Error: Docker is not running. Please start Docker Desktop first." -ForegroundColor Red
    exit 1
}

# Start the containers
Write-Host "Starting containers..." -ForegroundColor Yellow
docker-compose up -d

# Wait for services to be ready
Write-Host "Waiting for Odoo to be ready..." -ForegroundColor Yellow
Start-Sleep -Seconds 10

# Check container status
Write-Host "`nContainer Status:" -ForegroundColor Cyan
docker-compose ps

Write-Host "`n" -NoNewline
Write-Host "Odoo 19 is now running!" -ForegroundColor Green
Write-Host "Access Odoo at: http://localhost:8069" -ForegroundColor Cyan
Write-Host "Default credentials: admin / admin" -ForegroundColor Cyan
Write-Host "`nTo stop: Run scripts/stop-odoo.ps1" -ForegroundColor Yellow
