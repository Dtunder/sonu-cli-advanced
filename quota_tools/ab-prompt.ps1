param(
    [string]$PromptA,
    [string]$PromptB,
    [string]$Model = "gemini-2.5-flash",
    [string]$LogFile = "$env:USERPROFILE\.claude\quota_telemetry.jsonl"
)
# Usage: .\ab-prompt.ps1 -PromptA "Fix bug in auth.py" -PromptB "Repair the authentication module bug"
# Measures token length as proxy for cost. Run both through gemini -p if tokens equal.
# Phase-3 Regel: A/B Prompt Test.

function Count-Tokens([string]$s) {
    # Rough: 1 token ≈ 4 chars for English, 3 for German/code mix
    [Math]::Ceiling($s.Length / 3.5)
}

$tA = Count-Tokens $PromptA
$tB = Count-Tokens $PromptB

"--- A/B Prompt Analysis ---"
"Prompt A: ~$tA tokens"
"Prompt B: ~$tB tokens"
$winner = if ($tA -le $tB) { "A" } else { "B" }
$saved  = [Math]::Abs($tA - $tB)
"Winner: Prompt $winner (saves ~$saved tokens per call)"
if ($saved -gt 0) {
    "At 1000 calls: ~$($saved * 1000) tokens saved"
}
""
"Shorter prompt:"
if ($tA -le $tB) { $PromptA } else { $PromptB }
