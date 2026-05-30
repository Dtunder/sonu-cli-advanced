param([string]$Range = "HEAD~1..HEAD")
git diff -U0 $Range
# Usage: .\diff-zero.ps1 -Range "main..feature"
# Zero-context diff for AI review. Regel 42.
