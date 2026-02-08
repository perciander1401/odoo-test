docker logs --tail 300 odoo19-web 2>&1 | Out-File -FilePath "$env:TEMP\odoo_logs.txt" -Encoding utf8
Get-Content "$env:TEMP\odoo_logs.txt" | Where-Object { $_ -match "MCP Chat" } | Select-Object -Last 60
