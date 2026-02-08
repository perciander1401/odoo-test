# Rebuild Odoo 19 Docker Environment
# Este script reconstruye la imagen de Docker con las nuevas dependencias

$ErrorActionPreference = "Stop"

Write-Host "Rebuilding Odoo 19 Docker environment..." -ForegroundColor Yellow

# Navegar al directorio del proyecto
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

# Detener contenedores
Write-Host "Stopping containers..." -ForegroundColor Cyan
docker-compose down

# Reconstruir imagen
Write-Host "Building new image with dependencies..." -ForegroundColor Cyan
docker-compose build --no-cache

# Iniciar contenedores
Write-Host "Starting containers..." -ForegroundColor Cyan
docker-compose up -d

# Verificar estado
Write-Host "`nContainer status:" -ForegroundColor Green
docker-compose ps

Write-Host "`nOdoo 19 environment rebuilt successfully!" -ForegroundColor Green
Write-Host "Access Odoo at: http://localhost:8069" -ForegroundColor Cyan
