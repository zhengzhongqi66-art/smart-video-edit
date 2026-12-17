# Windows PowerShell 5.1+ / PowerShell 7. Requires an existing, configured runtime.
param(
    [ValidateSet('amber','orbit','pulse')][string]$Demo = 'pulse',
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}$')][string]$Project = ('example-' + [guid]::NewGuid().ToString('N').Substring(0,10))
)
$ErrorActionPreference = 'Stop'
$base = Split-Path -Parent $PSScriptRoot
$entry = Join-Path $base 'director.cmd'
$folder = Join-Path (Join-Path $base 'projects') $Project
if (Test-Path -LiteralPath $folder) { throw 'Use a new project ID. No files changed.' }
function Run-Director {
    $lines = @(& $entry @args)
    if ($LASTEXITCODE -ne 0) { throw "director.cmd failed: $lines" }
    return ($lines[-1] | ConvertFrom-Json)
}
$prior = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new()
    $support = Run-Director skill doctor
    if (-not $support.ready) { throw 'Check the environment first.' }
    if ($Demo -eq 'pulse') {
        $draft = Run-Director skill drive demo --project $Project
    } else {
        $draft = Run-Director skill scene --preset $Demo --project $Project
    }
    if ($draft.project -ne $Project) { throw 'Unexpected project.' }
    $clip = Run-Director render $Project
    if (-not $clip.version) { throw 'No render receipt.' }
    $audit = Run-Director delivery verify $Project $clip.version
    if ($audit.technical -ne 'pass' -or $draft.frames -ne $audit.frames) { throw 'Delivery mismatch.' }
    $where = Run-Director skill locate $Project $clip.version --at 3.25
    if ($Demo -eq 'pulse' -and $where.position.sources[0].grid_frame -ne 84) { throw 'Clock mismatch.' }
    [pscustomobject]@{
        project=$Project; version=$clip.version; movie=$audit.movie
        seconds=$audit.seconds; verify=$audit.technical; elapsed=$clip.usage.elapsed_s
        frame=$where.position.frame; sha256=$audit.sha256
    } | ConvertTo-Json
} finally {
    [Console]::OutputEncoding = $prior
}
