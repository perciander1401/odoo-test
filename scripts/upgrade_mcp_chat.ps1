# Wait for Odoo to be ready
for ($i = 0; $i -lt 30; $i++) {
    try {
        $r = Invoke-WebRequest -Uri 'http://localhost:8069/web' -UseBasicParsing -TimeoutSec 5
        if ($r.StatusCode -eq 200) { Write-Host "Odoo ready"; break }
    } catch {}
    Start-Sleep 3
}

$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession

$loginBody = '{"jsonrpc":"2.0","id":1,"method":"call","params":{"db":"alc-test","login":"ceo@alc-ti.com","password":"qwerty$321"}}'
$loginResult = Invoke-RestMethod -Uri 'http://localhost:8069/web/session/authenticate' -Method Post -Body $loginBody -ContentType 'application/json' -WebSession $session
Write-Host "Login UID: $($loginResult.result.uid)"

$searchBody = '{"jsonrpc":"2.0","id":2,"method":"call","params":{"model":"ir.module.module","method":"search_read","args":[[["name","=","mcp_chat"]]],"kwargs":{"fields":["id","name","state"],"limit":1}}}'
$searchResult = Invoke-RestMethod -Uri 'http://localhost:8069/web/dataset/call_kw/ir.module.module/search_read' -Method Post -Body $searchBody -ContentType 'application/json' -WebSession $session

$moduleId = $searchResult.result[0].id
Write-Host "Module ID: $moduleId"

$upgradeBody = "{`"jsonrpc`":`"2.0`",`"id`":3,`"method`":`"call`",`"params`":{`"model`":`"ir.module.module`",`"method`":`"button_immediate_upgrade`",`"args`":[[$moduleId]],`"kwargs`":{}}}"
Write-Host "Upgrading..."
$upgradeResult = Invoke-RestMethod -Uri 'http://localhost:8069/web/dataset/call_kw/ir.module.module/button_immediate_upgrade' -Method Post -Body $upgradeBody -ContentType 'application/json' -WebSession $session -TimeoutSec 120
Write-Host "Done!"
