param([Parameter(ValueFromPipeline=$true)][string]$Line)
process { $Line -replace "`e\[[0-9;?]*[a-zA-Z]", "" -replace "`e\][^`e]*`e\\", "" }
# Usage: Get-Content build.log | .\ansi-strip.ps1
# Strips ANSI color/escape codes before piping logs into Claude. Regel 36.
