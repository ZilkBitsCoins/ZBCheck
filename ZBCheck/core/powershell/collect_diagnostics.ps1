#requires -Version 5.1
<#
    ZBCheck read-only diagnostics collector.

    This script only reads WMI/CIM, the registry, Windows services, the system
    event log and (when present) the Office OSPP licensing helper.  It does not
    change configuration, activate products, alter Defender/Firewall, download
    files or require administrator privileges.

    Output: one UTF-8 JSON object on stdout.  Never include user names, computer
    names, serial numbers, product keys, IP/MAC addresses or event messages in
    the output.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
} catch {
    # Older hosts can fail here; JSON output is still usable.
}

function Add-CollectorError {
    param(
        [Parameter(Mandatory = $true)][string]$Section,
        [Parameter(Mandatory = $true)][System.Exception]$Exception
    )
    try {
        [void]$collectorErrors.Add([ordered]@{
            section = $Section
            type    = $Exception.GetType().Name
        })
    } catch {
        # Never allow diagnostics of the collector to break the report.
    }
}

function Get-RegistryValue {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Name
    )
    try {
        $item = Get-ItemProperty -LiteralPath $Path -Name $Name -ErrorAction Stop
        return $item.$Name
    } catch {
        return $null
    }
}

function ConvertTo-IsoDate {
    param($Value)
    if ($null -eq $Value) { return $null }
    try {
        return ([datetime]$Value).ToUniversalTime().ToString("o")
    } catch {
        return $null
    }
}

function Get-OfficeArchitectureName {
    param($Platform)
    if ($null -eq $Platform) { return "unknown" }
    $value = [string]$Platform
    if ($value -match "x64|64") { return "x64" }
    if ($value -match "x86|32") { return "x86" }
    return $value
}

$collectorErrors = New-Object System.Collections.ArrayList
$result = [ordered]@{
    schema_version = 1
    generated_at   = (Get-Date).ToUniversalTime().ToString("o")
    collector      = [ordered]@{
        powershell_version = $PSVersionTable.PSVersion.ToString()
        edition            = [string]$PSVersionTable.PSEdition
        errors             = @()
    }
    windows        = [ordered]@{ available = $false }
    office         = [ordered]@{ available = $false; products = @(); licenses = @(); licensing_status = "unknown" }
    hardware       = [ordered]@{ available = $false; disks = @(); gpus = @() }
    services       = @()
    diagnostics    = [ordered]@{ available = $false; event_errors = @() }
}

# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------
try {
    $os = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
    $winVersionKey = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    $displayVersion = Get-RegistryValue -Path $winVersionKey -Name "DisplayVersion"
    $editionId = Get-RegistryValue -Path $winVersionKey -Name "EditionID"
    $ubr = Get-RegistryValue -Path $winVersionKey -Name "UBR"
    $build = [string]$os.BuildNumber
    $fullBuild = $build
    if ($null -ne $ubr -and [string]$ubr -ne "") { $fullBuild = "$build.$ubr" }

    $activation = [ordered]@{
        status_code   = $null
        status        = "unknown"
        license_name  = $null
        grace_minutes = $null
    }
    try {
        $appId = "55c92734-d682-4d71-983e-d6ec3f16059f"
        $products = @(Get-CimInstance -ClassName SoftwareLicensingProduct -Filter "ApplicationID='$appId' AND PartialProductKey IS NOT NULL" -ErrorAction Stop)
        $best = $null
        foreach ($candidate in $products) {
            if ($null -eq $best) {
                $best = $candidate
                continue
            }
            if ([int]$candidate.LicenseStatus -eq 1 -and [int]$best.LicenseStatus -ne 1) {
                $best = $candidate
            }
        }
        if ($null -ne $best) {
            $statusNames = @{
                0 = "unlicensed"
                1 = "licensed"
                2 = "oob_grace"
                3 = "oot_grace"
                4 = "non_genuine"
                5 = "notification"
                6 = "extended_grace"
            }
            $activation.status_code = [int]$best.LicenseStatus
            $activation.status = if ($statusNames.ContainsKey([int]$best.LicenseStatus)) { $statusNames[[int]$best.LicenseStatus] } else { "unknown" }
            $activation.license_name = [string]$best.Name
            if ($null -ne $best.GracePeriodRemaining) {
                $activation.grace_minutes = [int]$best.GracePeriodRemaining
            }
        }
    } catch {
        Add-CollectorError -Section "windows.activation" -Exception $_.Exception
    }

    $lastUpdate = [ordered]@{ id = $null; installed_on = $null }
    try {
        $hotfix = Get-HotFix -ErrorAction Stop | Where-Object { $_.InstalledOn } | Sort-Object InstalledOn -Descending | Select-Object -First 1
        if ($null -ne $hotfix) {
            $lastUpdate.id = [string]$hotfix.HotFixID
            $lastUpdate.installed_on = ConvertTo-IsoDate $hotfix.InstalledOn
        }
    } catch {
        Add-CollectorError -Section "windows.last_update" -Exception $_.Exception
    }

    $result.windows = [ordered]@{
        available        = $true
        product_name     = [string]$os.Caption
        edition          = if ($editionId) { [string]$editionId } else { [string]$os.Caption }
        version          = [string]$os.Version
        display_version  = if ($displayVersion) { [string]$displayVersion } else { $null }
        build            = $build
        ubr              = if ($null -ne $ubr) { [int]$ubr } else { $null }
        full_build       = $fullBuild
        architecture     = [string]$os.OSArchitecture
        install_date     = ConvertTo-IsoDate $os.InstallDate
        last_boot        = ConvertTo-IsoDate $os.LastBootUpTime
        last_update      = $lastUpdate
        activation       = $activation
    }
} catch {
    Add-CollectorError -Section "windows" -Exception $_.Exception
}

# ---------------------------------------------------------------------------
# Office (Click-to-Run / Microsoft Store detection, read-only licensing query)
# ---------------------------------------------------------------------------
try {
    $c2rKey = "HKLM:\SOFTWARE\Microsoft\Office\ClickToRun\Configuration"
    $c2rProductIds = Get-RegistryValue -Path $c2rKey -Name "ProductReleaseIds"
    $c2rVersion = Get-RegistryValue -Path $c2rKey -Name "VersionToReport"
    $c2rPlatform = Get-RegistryValue -Path $c2rKey -Name "Platform"
    $c2rChannel = Get-RegistryValue -Path $c2rKey -Name "CDNBaseUrl"
    $c2rCulture = Get-RegistryValue -Path $c2rKey -Name "ClientCulture"

    $products = New-Object System.Collections.ArrayList
    if ($c2rProductIds) {
        foreach ($product in ([string]$c2rProductIds -split ",")) {
            $trimmed = $product.Trim()
            if ($trimmed -ne "") { [void]$products.Add($trimmed) }
        }
    }

    $appxDetected = $false
    try {
        $appxOffice = @(Get-AppxPackage -Name "Microsoft.Office.Desktop" -ErrorAction Stop)
        foreach ($appx in $appxOffice) {
            $appxDetected = $true
            $label = "Microsoft Store Office"
            if ($appx.Name) { $label = [string]$appx.Name }
            if (-not $products.Contains($label)) { [void]$products.Add($label) }
        }
    } catch {
        # Appx cmdlets are not available in every PowerShell edition.
    }

    $licenses = New-Object System.Collections.ArrayList
    $licenseStatus = "unknown"
    $osppCandidates = @(
        (Join-Path $env:ProgramFiles "Microsoft Office\Office16\ospp.vbs"),
        (Join-Path $env:ProgramFiles "Microsoft Office\Office15\ospp.vbs"),
        (Join-Path $env:ProgramFiles "Microsoft Office\root\Office16\ospp.vbs")
    )
    if (${env:ProgramFiles(x86)}) {
        $osppCandidates += (Join-Path ${env:ProgramFiles(x86)} "Microsoft Office\Office16\ospp.vbs")
        $osppCandidates += (Join-Path ${env:ProgramFiles(x86)} "Microsoft Office\Office15\ospp.vbs")
        $osppCandidates += (Join-Path ${env:ProgramFiles(x86)} "Microsoft Office\root\Office16\ospp.vbs")
    }
    $ospp = $osppCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) } | Select-Object -First 1
    if ($ospp) {
        try {
            $cscript = Join-Path $env:SystemRoot "System32\cscript.exe"
            $output = @(& $cscript //nologo $ospp /dstatus 2>$null)
            $current = [ordered]@{ name = $null; status = $null; description = $null }
            $seenLicensed = $false
            $seenUnlicensed = $false
            foreach ($line in $output) {
                if ($line -match "^LICENSE NAME:\s*(.+)$") {
                    if ($current.name) { [void]$licenses.Add([ordered]@{ name = $current.name; status = $current.status; description = $current.description }) }
                    $current = [ordered]@{ name = $Matches[1].Trim(); status = $null; description = $null }
                } elseif ($line -match "^LICENSE STATUS:\s*(.+)$") {
                    $rawStatus = $Matches[1].Trim()
                    $clean = ($rawStatus -replace "-", "").Trim().ToUpperInvariant()
                    $current.status = if ($clean -eq "LICENSED") {
                        $seenLicensed = $true
                        "licensed"
                    } elseif ($clean -eq "UNLICENSED") {
                        $seenUnlicensed = $true
                        "unlicensed"
                    } elseif ($clean -match "OOB_GRACE|OOT_GRACE") {
                        "grace"
                    } elseif ($clean -eq "NON_GENUINE") {
                        "non_genuine"
                    } elseif ($clean -eq "NOTIFICATION") {
                        "notification"
                    } else {
                        "unknown"
                    }
                } elseif ($line -match "^LICENSE DESCRIPTION:\s*(.+)$") {
                    $current.description = $Matches[1].Trim()
                }
            }
            if ($current.name) { [void]$licenses.Add([ordered]@{ name = $current.name; status = $current.status; description = $current.description }) }
            if ($seenLicensed) { $licenseStatus = "licensed" }
            elseif ($seenUnlicensed) { $licenseStatus = "unlicensed" }
            elseif ($licenses.Count -gt 0) { $licenseStatus = "unknown" }
        } catch {
            Add-CollectorError -Section "office.licensing" -Exception $_.Exception
        }
    }

    $officeAvailable = ($products.Count -gt 0) -or [bool]$c2rVersion -or $appxDetected
    $channelName = $null
    if ($c2rChannel) {
        $channelText = [string]$c2rChannel
        $channelMap = @{
            "492350f6-3a01-4f97-b9c0-c7c6ddf67d60" = "Current Channel"
            "64256afe-f5d9-4f86-8936-8840a6a4f5be" = "Current Channel (Preview)"
            "55336b82-a18d-4dd6-b5f6-9e5095c314a6" = "Monthly Enterprise Channel"
            "7ffbc6bf-bc32-4f92-8982-f9dd17fd3114" = "Semi-Annual Enterprise Channel"
            "b8f9b850-328d-4355-9145-c59439a0c4cf" = "Semi-Annual Enterprise Channel (Preview)"
            "5440fd1f-7ec2-4511-a24d-29a1c3ce1c03" = "Beta Channel"
        }
        if ($channelText -match "([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})") {
            $channelId = $Matches[1].ToLowerInvariant()
            if ($channelMap.ContainsKey($channelId)) { $channelName = $channelMap[$channelId] }
        } elseif ($channelText -match "^[a-zA-Z][a-zA-Z0-9+.-]*://") {
            # Never expose a registry/CDN URL in the report.
            $channelName = $null
        } elseif ($channelText -match "MonthlyEnterprise") {
            $channelName = "Monthly Enterprise Channel"
        } elseif ($channelText -match "SemiAnnual") {
            $channelName = "Semi-Annual Enterprise Channel"
        } elseif ($channelText -match "Current") {
            $channelName = "Current Channel"
        } elseif ($channelText -match "Perpetual") {
            $channelName = "Perpetual Channel"
        } elseif ($channelText -notmatch "[\\/]") {
            $channelName = $channelText
        }
    }

    $result.office = [ordered]@{
        available        = $officeAvailable
        products         = @($products)
        version          = if ($c2rVersion) { [string]$c2rVersion } else { $null }
        architecture     = Get-OfficeArchitectureName $c2rPlatform
        update_channel   = if ($channelName) { [string]$channelName } else { $null }
        culture          = if ($c2rCulture) { [string]$c2rCulture } else { $null }
        licensing_status = $licenseStatus
        licenses         = @($licenses)
        source           = if ($c2rVersion) { "Click-to-Run" } elseif ($appxDetected) { "Microsoft Store" } else { "unknown" }
    }
} catch {
    Add-CollectorError -Section "office" -Exception $_.Exception
}

# ---------------------------------------------------------------------------
# Hardware (no serial numbers or unique device identifiers)
# ---------------------------------------------------------------------------
try {
    $cpu = Get-CimInstance -ClassName Win32_Processor -ErrorAction Stop | Select-Object -First 1
    $computerSystem = Get-CimInstance -ClassName Win32_ComputerSystem -ErrorAction Stop
    $osForMemory = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
    $disks = New-Object System.Collections.ArrayList
    foreach ($disk in @(Get-CimInstance -ClassName Win32_LogicalDisk -Filter "DriveType=3" -ErrorAction SilentlyContinue)) {
        $size = [int64]$disk.Size
        $free = [int64]$disk.FreeSpace
        $usedPercent = $null
        if ($size -gt 0) { $usedPercent = [math]::Round((($size - $free) / $size) * 100, 1) }
        [void]$disks.Add([ordered]@{
            drive        = [string]$disk.DeviceID
            label        = [string]$disk.VolumeName
            filesystem   = [string]$disk.FileSystem
            total_bytes  = $size
            free_bytes   = $free
            used_percent = $usedPercent
        })
    }
    $gpus = New-Object System.Collections.ArrayList
    foreach ($gpu in @(Get-CimInstance -ClassName Win32_VideoController -ErrorAction SilentlyContinue | Select-Object -First 4)) {
        [void]$gpus.Add([ordered]@{ name = [string]$gpu.Name })
    }
    $totalMemory = 0
    if ($computerSystem.TotalPhysicalMemory) { $totalMemory = [int64]$computerSystem.TotalPhysicalMemory }
    $freeMemory = 0
    if ($osForMemory.FreePhysicalMemory) { $freeMemory = [int64]$osForMemory.FreePhysicalMemory * 1024 }
    $result.hardware = [ordered]@{
        available = $true
        cpu       = [ordered]@{
            name               = if ($cpu) { [string]$cpu.Name } else { $null }
            manufacturer       = if ($cpu) { [string]$cpu.Manufacturer } else { $null }
            cores              = if ($cpu) { [int]$cpu.NumberOfCores } else { $null }
            logical_processors = if ($cpu) { [int]$cpu.NumberOfLogicalProcessors } else { $null }
            max_clock_mhz      = if ($cpu) { [int]$cpu.MaxClockSpeed } else { $null }
        }
        memory    = [ordered]@{
            total_bytes = $totalMemory
            free_bytes  = $freeMemory
        }
        system    = [ordered]@{
            manufacturer = [string]$computerSystem.Manufacturer
            model        = [string]$computerSystem.Model
        }
        disks     = @($disks)
        gpus      = @($gpus)
    }
} catch {
    Add-CollectorError -Section "hardware" -Exception $_.Exception
}

# ---------------------------------------------------------------------------
# Relevant Windows services
# ---------------------------------------------------------------------------
try {
    $serviceNames = @(
        "wuauserv", "bits", "cryptsvc", "sppsvc", "WinDefend", "SecurityHealthService",
        "MpsSvc", "Dnscache", "LanmanServer", "LanmanWorkstation", "Winmgmt",
        "TermService", "OfficeClickToRun", "ClipSVC", "LicenseManager", "w32time"
    )
    $cimServices = @{}
    foreach ($service in @(Get-CimInstance -ClassName Win32_Service -ErrorAction SilentlyContinue)) {
        $cimServices[[string]$service.Name.ToLowerInvariant()] = $service
    }
    $serviceList = New-Object System.Collections.ArrayList
    foreach ($name in $serviceNames) {
        $service = Get-Service -Name $name -ErrorAction SilentlyContinue
        if ($null -eq $service) { continue }
        $startMode = $null
        $cim = $cimServices[[string]$name.ToLowerInvariant()]
        if ($null -ne $cim) { $startMode = [string]$cim.StartMode }
        [void]$serviceList.Add([ordered]@{
            name         = [string]$service.Name
            display_name = [string]$service.DisplayName
            status       = [string]$service.Status
            start_mode   = $startMode
        })
    }
    $result.services = @($serviceList)
} catch {
    Add-CollectorError -Section "services" -Exception $_.Exception
}

# ---------------------------------------------------------------------------
# Read-only health facts (no remediation)
# ---------------------------------------------------------------------------
try {
    $defender = [ordered]@{
        available           = $false
        real_time_enabled   = $null
        antivirus_enabled   = $null
        signature_age_days  = $null
    }
    try {
        $mp = Get-MpComputerStatus -ErrorAction Stop
        $defender.available = $true
        $defender.real_time_enabled = [bool]$mp.RealTimeProtectionEnabled
        $defender.antivirus_enabled = [bool]$mp.AntivirusEnabled
        if ($mp.AntivirusSignatureAge -ne $null) { $defender.signature_age_days = [int]$mp.AntivirusSignatureAge }
    } catch {
        Add-CollectorError -Section "diagnostics.defender" -Exception $_.Exception
    }

    $firewall = [ordered]@{ available = $false; profiles = @() }
    try {
        $profiles = New-Object System.Collections.ArrayList
        foreach ($profile in @(Get-NetFirewallProfile -PolicyStore ActiveStore -ErrorAction Stop)) {
            [void]$profiles.Add([ordered]@{
                name    = [string]$profile.Name
                enabled = [bool]$profile.Enabled
            })
        }
        $firewall.available = $true
        $firewall.profiles = @($profiles)
    } catch {
        Add-CollectorError -Section "diagnostics.firewall" -Exception $_.Exception
    }

    $pendingReboot = $false
    foreach ($key in @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending",
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"
    )) {
        if (Test-Path -LiteralPath $key) { $pendingReboot = $true }
    }
    try {
        $pendingFileRename = Get-ItemProperty -LiteralPath "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager" -Name "PendingFileRenameOperations" -ErrorAction Stop
        if ($pendingFileRename.PendingFileRenameOperations) { $pendingReboot = $true }
    } catch {
        # Value absent is the normal case.
    }

    $uptimeHours = $null
    try {
        # "Tiempo encendido" should reflect the last real power-on. With Windows
        # Fast Startup (HiberbootEnabled) a shutdown is a hibernate, so
        # Win32_OperatingSystem.LastBootUpTime stays at the last full boot and
        # overstates uptime. The Kernel-Boot event 27 (boot type 0x0 = cold
        # boot, 0x1 = resume from hibernation) is logged on both, so it gives
        # the true last power-on time.
        $os = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
        $powerOn = $os.LastBootUpTime
        try {
            $bootEvent = Get-WinEvent -FilterHashtable @{
                LogName      = "System"
                ProviderName = "Microsoft-Windows-Kernel-Boot"
                Id           = 27
            } -MaxEvents 1 -ErrorAction Stop | Select-Object -First 1
            if ($bootEvent -and $bootEvent.TimeCreated -gt $powerOn) {
                $powerOn = $bootEvent.TimeCreated
            }
        } catch {
            # Event log unavailable or cleared; fall back to LastBootUpTime.
        }
        $uptimeHours = [math]::Round(((Get-Date) - $powerOn).TotalHours, 1)
    } catch {
        Add-CollectorError -Section "diagnostics.uptime" -Exception $_.Exception
    }

    $eventErrors = New-Object System.Collections.ArrayList
    $eventWarningCount = 0
    try {
        $events = @(Get-WinEvent -FilterHashtable @{
            LogName = "System"
            Level   = 1, 2
            StartTime = (Get-Date).AddDays(-7)
        } -MaxEvents 50 -ErrorAction Stop)
        foreach ($event in @($events | Where-Object { $_.Level -eq 1 })) {
            [void]$eventErrors.Add([ordered]@{
                time     = ConvertTo-IsoDate $event.TimeCreated
                id       = [int]$event.Id
                provider = [string]$event.ProviderName
                level    = "error"
            })
        }
        $eventWarningCount = @($events | Where-Object { $_.Level -eq 2 }).Count
    } catch {
        # Get-WinEvent throws when no matching events exist; that is not an error.
        $message = [string]$_.Exception.Message
        if ($message -notmatch "No events were found|No events found") {
            Add-CollectorError -Section "diagnostics.events" -Exception $_.Exception
        }
    }

    $result.diagnostics = [ordered]@{
        available           = $true
        defender            = $defender
        firewall            = $firewall
        pending_reboot      = $pendingReboot
        uptime_hours        = $uptimeHours
        event_errors        = @($eventErrors)
        event_warning_count = $eventWarningCount
    }
} catch {
    Add-CollectorError -Section "diagnostics" -Exception $_.Exception
}

$result.collector.errors = @($collectorErrors)
$result | ConvertTo-Json -Depth 12 -Compress
