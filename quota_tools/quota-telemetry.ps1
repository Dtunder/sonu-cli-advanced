param(
    [string]$Task,
    [int]$InputTokens,
    [int]$OutputTokens,
    [string]$Model = "unknown",
    [string]$LogFile = "$env:USERPROFILE\.claude\quota_telemetry.jsonl"
)
# Usage: .\quota-telemetry.ps1 -Task "fix auth bug" -InputTokens 800 -OutputTokens 200 -Model "sonnet"
# Phase-3 Regel: Quota Telemetry. Append JSONL, weekly top-10 via -Report flag.

if ($args -contains '-Report') {
    if (-not (Test-Path $LogFile)) { "No telemetry yet."; return }
    Get-Content $LogFile | ForEach-Object { $_ | ConvertFrom-Json } |
        Group-Object Task | Sort-Object { ($_.Group | Measure-Object -Property TotalTokens -Sum).Sum } -Descending |
        Select-Object -First 10 | ForEach-Object {
            $sum = ($_.Group | Measure-Object -Property TotalTokens -Sum).Sum
            "{0,8} tokens — {1}" -f $sum, $_.Name
        }
    return
}

$entry = [PSCustomObject]@{
    ts          = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss")
    task        = $Task
    model       = $Model
    inputTok    = $InputTokens
    outputTok   = $OutputTokens
    TotalTokens = $InputTokens + $OutputTokens
}
$entry | ConvertTo-Json -Compress | Add-Content -Path $LogFile -Encoding utf8
"Logged: $($entry.TotalTokens) tokens for '$Task'"
