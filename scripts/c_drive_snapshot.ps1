# Lists files under the user's C: temp folder and real Blender config, for a before/after diff
# around a test run (complements the Python audit hook, which cannot see child processes).
param([string]$Out)
$roots = @($env:TEMP, "$env:APPDATA\Blender Foundation", "$env:LOCALAPPDATA\Blender Foundation")
$items = foreach ($r in $roots) {
    if (Test-Path $r) {
        Get-ChildItem $r -Recurse -Force -File -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -notmatch '\\Temp\\claude\\' } |
            ForEach-Object { "$($_.FullName)|$($_.Length)|$($_.LastWriteTimeUtc.Ticks)" }
    }
}
$items | Sort-Object | Set-Content -Encoding utf8 $Out
