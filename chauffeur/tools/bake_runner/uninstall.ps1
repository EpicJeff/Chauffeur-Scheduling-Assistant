param([switch]$Purge)
$ErrorActionPreference = 'Stop'
$task = Get-ScheduledTask -TaskName 'Chauffeur bake runner' -ErrorAction SilentlyContinue
if ($task) {
    Stop-ScheduledTask -TaskName 'Chauffeur bake runner' -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName 'Chauffeur bake runner' -Confirm:$false
}
if ($Purge) {
    $runnerHome = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'ChauffeurBakeRunner'))
    $expected = [IO.Path]::Combine([IO.Path]::GetFullPath($env:LOCALAPPDATA), 'ChauffeurBakeRunner')
    if ($runnerHome -ne $expected -or (Split-Path $runnerHome -Leaf) -ne 'ChauffeurBakeRunner') { throw 'Unexpected runner directory.' }
    if (Test-Path -LiteralPath $runnerHome) { Remove-Item -LiteralPath $runnerHome -Recurse -Force }
}
Write-Host 'Chauffeur bake runner task removed.'
