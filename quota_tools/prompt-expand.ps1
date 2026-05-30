param([string]$ShortRef)
# Usage: .\prompt-expand.ps1 "@fix:src/auth.py:42"
# Expands @fix:FILE:LINE into a full Claude-ready context snippet.
# Phase-3 Regel: Prompt-as-URL. Reduces typing overhead + ensures consistent format.

if ($ShortRef -match '^@fix:(.+):(\d+)$') {
    $file = $Matches[1]; $line = [int]$Matches[2]
    if (-not (Test-Path $file)) { "File not found: $file"; exit 1 }
    $lines = Get-Content $file
    $start = [Math]::Max(0, $line - 6)
    $end   = [Math]::Min($lines.Count - 1, $line + 4)
    $snippet = ($start..$end | ForEach-Object { "{0,4}: {1}" -f ($_ + 1), $lines[$_] }) -join "`n"
    "Fix bug in $file line $line.`n``````n$snippet`n``````"
} elseif ($ShortRef -match '^@review:(.+)$') {
    $file = $Matches[1]
    "Review $file for correctness, efficiency, and simplification. Raw diff only if unchanged."
} elseif ($ShortRef -match '^@explain:(.+):(\d+)$') {
    $file = $Matches[1]; $line = [int]$Matches[2]
    "Explain what line $line in $file does. One sentence."
} else {
    "Unknown ref format. Use: @fix:FILE:LINE | @review:FILE | @explain:FILE:LINE"
}
