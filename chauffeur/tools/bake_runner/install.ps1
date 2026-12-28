$ErrorActionPreference = 'Stop'
$runnerHome = Join-Path $env:LOCALAPPDATA 'ChauffeurBakeRunner'
$url = (Read-Host 'Chauffeur app base URL (ending in /)').Trim()
$parsed = $null
if (-not [Uri]::TryCreate($url, [UriKind]::Absolute, [ref]$parsed) -or $parsed.Scheme -notin @('http', 'https') -or -not $url.EndsWith('/') -or $parsed.UserInfo -or $parsed.Query -or $parsed.Fragment) {
    throw 'Enter an HTTP(S) app base URL ending in /, without credentials or query.'
}
$secureToken = Read-Host 'Bake runner token' -AsSecureString
if ($secureToken.Length -eq 0) { throw 'A runner token is required.' }
$python = (Get-Command python -ErrorAction Stop).Source
$configPath = Join-Path $runnerHome 'config.json'
$chrome = ''
$blender = ''
$launcherSource = Join-Path $PSScriptRoot 'bake_runner.py'

function Test-RunnerBlender([string]$candidate) {
    & $python $launcherSource "--find-blender=$candidate" | Out-Null
    return ($LASTEXITCODE -eq 0)
}

if (Test-Path -LiteralPath $configPath -PathType Leaf) {
    $previous = $null
    try {
        $previous = [IO.File]::ReadAllText($configPath) | ConvertFrom-Json
    } catch {
        Write-Host 'The previous bake runner settings could not be reused.'
    }
    if ($previous.chrome -is [string] -and $previous.chrome -and
        (Test-Path -LiteralPath $previous.chrome -PathType Leaf -ErrorAction SilentlyContinue)) {
        $chrome = $previous.chrome
    }
    if ($previous.blender -is [string] -and $previous.blender) {
        if (Test-RunnerBlender $previous.blender) {
            $blender = $previous.blender
        } else {
            Write-Host 'The saved Blender could not be verified.'
        }
    }
    $previous = $null
}

if (-not $blender) {
    & $python $launcherSource --find-blender
    if ($LASTEXITCODE -ne 0) {
        while ($true) {
            $candidate = (Read-Host 'Path to Blender 5.3 or newer (Enter to skip)').Trim().Trim('"')
            if (-not $candidate) { break }
            if (Test-RunnerBlender $candidate) {
                $blender = (Resolve-Path -LiteralPath $candidate).ProviderPath
                break
            }
            Write-Host 'Blender 5.3 or newer could not be verified.'
        }
    }
}
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonw)) { $pythonw = $python }
$launcher = Join-Path $runnerHome 'bake_runner.py'
Stop-ScheduledTask -TaskName 'Chauffeur bake runner' -ErrorAction SilentlyContinue
& $python (Join-Path $PSScriptRoot 'bake_runner.py') --stop-profile
if ($LASTEXITCODE -ne 0) { throw 'Could not stop the previous runner Chrome.' }
New-Item -ItemType Directory -Path $runnerHome -Force | Out-Null
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
# Lock the directory before writing the secret, including on reinstall.
$acl = New-Object Security.AccessControl.DirectorySecurity
$acl.SetAccessRuleProtection($true, $false)
$rule = New-Object Security.AccessControl.FileSystemAccessRule($user, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
$acl.AddAccessRule($rule)
Set-Acl -LiteralPath $runnerHome -AclObject $acl
$address = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
try {
    $config = @{ url = $url; token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($address) }
    if ($chrome) { $config.chrome = $chrome }
    if ($blender) { $config.blender = $blender }
    [IO.File]::WriteAllText($configPath, ($config | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($address)
    $config = $null
    $secureToken.Dispose()
}
$fileAcl = New-Object Security.AccessControl.FileSecurity
$fileAcl.SetAccessRuleProtection($true, $false)
$fileAcl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($user, 'FullControl', 'Allow')))
Set-Acl -LiteralPath $configPath -AclObject $fileAcl
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'bake_runner.py') -Destination $launcher -Force
$baked = Join-Path $runnerHome 'baked'
New-Item -ItemType Directory -Path $baked -Force | Out-Null
# The installed script set must match the add-on after a reinstall as well.
Get-ChildItem -LiteralPath $baked -File -Filter '*.py' | ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force }
Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'baked') -File -Filter '*.py' | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $baked -Force
}
& $python $launcher --check
if ($LASTEXITCODE -ne 0) { throw 'The connection check failed. Check the URL and token.' }
$action = New-ScheduledTaskAction -Execute $pythonw -Argument ('"' + $launcher + '"')
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'Chauffeur bake runner' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName 'Chauffeur bake runner'
Write-Host 'Chauffeur bake runner installed and started. It will also start at logon.'
