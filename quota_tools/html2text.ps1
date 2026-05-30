$raw = [Console]::In.ReadToEnd()
$clean = $raw -replace '(?s)<script.*?</script>', '' `
              -replace '(?s)<style.*?</style>', '' `
              -replace '(?s)<!--.*?-->', '' `
              -replace '<[^>]+>', '' `
              -replace '&nbsp;', ' ' `
              -replace '&amp;', '&' `
              -replace '&lt;', '<' `
              -replace '&gt;', '>' `
              -replace '&quot;', '"' `
              -replace '\r?\n\s*\r?\n', "`n"
$clean.Trim()
# Usage: Invoke-WebRequest url | Select -Expand Content | .\html2text.ps1
# Radical innerText extraction. Regel 55. For real HTML->MD use pandoc.
