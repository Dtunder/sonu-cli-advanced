$raw = [Console]::In.ReadToEnd()
$raw | ConvertFrom-Json | ConvertTo-Json -Depth 100 -Compress
# Usage: Get-Content response.json | .\json-minify.ps1
# Strips whitespace from JSON before AI ingestion. Regel 31.
