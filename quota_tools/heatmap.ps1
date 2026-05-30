param(
    [string]$Action = "log",
    [string]$File,
    [string]$HeatFile = "$env:USERPROFILE\.claude\file_heatmap.jsonl"
)
# Usage:
#   .\heatmap.ps1 -Action log  -File "src/auth.py"   # record a read
#   .\heatmap.ps1 -Action top                         # show top 10 hot files
#   .\heatmap.ps1 -Action summarize -File "src/auth.py"  # suggest: create summary
# Phase-3 Regel: Hot-File Heatmap. Files >5 reads → summarize once, use summary.

switch ($Action) {
    "log" {
        if (-not $File) { "Usage: -Action log -File PATH"; return }
        @{ ts = (Get-Date -Format "s"); file = $File } | ConvertTo-Json -Compress |
            Add-Content -Path $HeatFile -Encoding utf8
    }
    "top" {
        if (-not (Test-Path $HeatFile)) { "No heatmap data yet."; return }
        Get-Content $HeatFile | ForEach-Object { ($_ | ConvertFrom-Json).file } |
            Group-Object | Sort-Object Count -Descending | Select-Object -First 10 |
            ForEach-Object { "{0,4}x  {1}" -f $_.Count, $_.Name }
    }
    "summarize" {
        if (-not $File) { "Usage: -Action summarize -File PATH"; return }
        if (-not (Test-Path $HeatFile)) { "No data."; return }
        $count = (Get-Content $HeatFile | ForEach-Object { ($_ | ConvertFrom-Json).file } |
            Where-Object { $_ -eq $File } | Measure-Object).Count
        if ($count -ge 5) {
            "HOT FILE ($count reads): Consider creating a summary cache."
            "Run: Get-Content '$File' | gemini -p 'Summarize key functions/types in 10 bullets' > '${File}.summary.md'"
        } else {
            "$File read $count times (threshold: 5). Not hot yet."
        }
    }
}
