param(
    [string]$Model = "gemma3:1b",
    [int]$MaxBullets = 5,
    [string]$Instruction = "Summarize in $MaxBullets bullet points, max 8 words each. No intro."
)
# Usage: Get-Content build.log | .\ollama-summarize.ps1
# Phase-3 Regel: Ollama Sidecar. Local LLM eats the log, Claude gets only bullets.
# Requires: winget install Ollama.Ollama && ollama pull gemma3:1b

$input_text = [Console]::In.ReadToEnd().Trim()
if (-not $input_text) { "No input."; return }
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    [Console]::Error.WriteLine("ollama not installed: winget install Ollama.Ollama")
    exit 1
}

$body = @{ model = $Model; prompt = "$Instruction`n`n$input_text"; stream = $false } | ConvertTo-Json -Compress
$resp = Invoke-RestMethod -Uri "http://localhost:11434/api/generate" -Method Post -Body $body -ContentType "application/json"
$resp.response.Trim()
