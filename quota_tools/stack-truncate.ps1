param([int]$Keep = 5)
$lines = @($input)
if ($lines.Count -le 2 * $Keep) { $lines; return }
$lines | Select-Object -First $Keep
"... [$($lines.Count - 2 * $Keep) frames truncated] ..."
$lines | Select-Object -Last $Keep
# Usage: Get-Content trace.log | .\stack-truncate.ps1 -Keep 5
# Keeps top+bottom N frames, drops the boring middle. Regel 37.
