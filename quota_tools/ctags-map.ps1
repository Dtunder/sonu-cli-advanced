param([string]$Path = ".")
if (-not (Get-Command ctags -ErrorAction SilentlyContinue)) {
    [Console]::Error.WriteLine("ctags not installed. winget install Universal-Ctags.Ctags")
    exit 1
}
ctags -R --fields=+ne -f - $Path | ForEach-Object {
    $p = $_ -split "`t"
    if ($p.Count -ge 3) { "{0}`t{1}`t{2}" -f $p[0], $p[1], $p[3] }
}
# Usage: .\ctags-map.ps1 -Path C:\Users\user\sonu-cli-advanced > tags.map
# Token-efficient code index: symbol, file, kind. Regel 44.
