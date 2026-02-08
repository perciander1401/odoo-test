# generate_ssl.ps1
# Generates self-signed SSL certificates for local/testing HTTPS.
# Usage: .\scripts\generate_ssl.ps1

$ErrorActionPreference = "Stop"

$sslDir = Join-Path $PSScriptRoot ".." "ssl" "certs"

if (-not (Test-Path $sslDir)) {
    New-Item -ItemType Directory -Path $sslDir -Force | Out-Null
    Write-Host "Created directory: $sslDir"
}

$certFile = Join-Path $sslDir "odoo.crt"
$keyFile  = Join-Path $sslDir "odoo.key"

if ((Test-Path $certFile) -and (Test-Path $keyFile)) {
    Write-Host "SSL certificates already exist at:"
    Write-Host "  Certificate: $certFile"
    Write-Host "  Key:         $keyFile"
    $overwrite = Read-Host "Overwrite? (y/N)"
    if ($overwrite -ne "y") {
        Write-Host "Skipped."
        exit 0
    }
}

Write-Host "Generating self-signed SSL certificate..."

# Check for openssl
$openssl = Get-Command openssl -ErrorAction SilentlyContinue
if (-not $openssl) {
    # Try Git's bundled openssl
    $gitPath = (Get-Command git -ErrorAction SilentlyContinue).Source
    if ($gitPath) {
        $gitBin = Split-Path (Split-Path $gitPath)
        $gitOpenssl = Join-Path $gitBin "usr" "bin" "openssl.exe"
        if (Test-Path $gitOpenssl) {
            $env:PATH = "$($env:PATH);$(Split-Path $gitOpenssl)"
            Write-Host "Using OpenSSL bundled with Git: $gitOpenssl"
        } else {
            Write-Error "OpenSSL not found. Install OpenSSL or Git for Windows."
            exit 1
        }
    } else {
        Write-Error "OpenSSL not found. Install OpenSSL or Git for Windows."
        exit 1
    }
}

openssl req -x509 -nodes -days 365 -newkey rsa:2048 `
    -keyout $keyFile `
    -out $certFile `
    -subj "/C=US/ST=Dev/L=Dev/O=Odoo-MCP/OU=Dev/CN=localhost" `
    -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

if ($LASTEXITCODE -eq 0) {
    Write-Host ""
    Write-Host "SSL certificates generated successfully:"
    Write-Host "  Certificate: $certFile"
    Write-Host "  Key:         $keyFile"
    Write-Host ""
    Write-Host "These are SELF-SIGNED certificates for development/testing only."
    Write-Host "For production, use Let's Encrypt or a trusted CA."
} else {
    Write-Error "Failed to generate SSL certificates."
    exit 1
}
