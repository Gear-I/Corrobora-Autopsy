<#
.SYNOPSIS
Makes a small NTFS disk that Windows itself writes to, and logs every action.

.DESCRIPTION
Shows which everyday actions make the created times in $STANDARD_INFORMATION and
$FILE_NAME differ. All content is invented.

Run it in Windows PowerShell as administrator:

    powershell -ExecutionPolicy Bypass -File scripts\make_windows_ntfs_test.ps1 -OutFolder C:\ntfs-test

What it does to the computer:
  - creates OutFolder, which must not exist yet, and writes only there
  - creates a 128 MB virtual disk file in it, attaches it, and formats that disk
  - does the file actions on that disk, then detaches it
7-Zip and Git's unzip.exe are used if they are installed. Otherwise their actions
are skipped, and the log says so.
It changes no other disk, installs nothing and uses no network. Before it
formats, it checks that the disk is the new, empty one that belongs to the file.

The result is test.vhd (raw content, with a 512-byte footer) and actions.json.
To compare them with the parser, run this without administrator rights. It needs
Python and the source code from https://github.com/Gear-I/Corrobora-Autopsy, and is
not part of the files for testers:

    python scripts/check_windows_ntfs_test.py C:\ntfs-test

-Practice does the same actions in OutFolder itself. It needs no administrator
rights and makes no disk, so it only shows that the actions run.

-EmptyDrive only makes the disk and leaves it attached and empty, for tests that
need a drive with little space. The script prints how to detach it. Windows also
detaches it at the next restart.
#>
param(
    [Parameter(Mandatory = $true)][string]$OutFolder,
    [switch]$Practice,
    [switch]$EmptyDrive
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
$DiskBytes = 128MB
$Tools = Join-Path $env:SystemRoot 'System32'
$OldCreated = New-Object DateTime 2020, 1, 1, 10, 0, 0, ([DateTimeKind]::Utc)
$OldCreated = $OldCreated.AddTicks(1234567)
$OldModified = $OldCreated.AddDays(400)
$script:Cases = New-Object Collections.ArrayList
$script:Failures = 0
$script:Skipped = New-Object Collections.ArrayList
$script:Programs = New-Object Collections.ArrayList

function Get-Now { [DateTime]::UtcNow.ToFileTimeUtc() }

function New-TestFile([string]$Path) {
    [IO.File]::WriteAllText($Path, "synthetic test content`r`n")
}

function Set-OldTimes([string]$Path) {
    [IO.File]::SetCreationTimeUtc($Path, $OldCreated)
    [IO.File]::SetLastWriteTimeUtc($Path, $OldModified)
}

function Invoke-Tool([string]$Name, [string[]]$Arguments, [int]$HighestGoodCode = 0) {
    # A full path stays as it is. Everything else comes from System32.
    $program = $Name
    if (-not [IO.Path]::IsPathRooted($Name)) { $program = Join-Path $Tools $Name }
    & $program @Arguments | Out-Null
    if ($LASTEXITCODE -gt $HighestGoodCode) { throw "$Name failed with code $LASTEXITCODE" }
}

function Wait-File([string]$Path) {
    # Explorer copies in the background.
    $end = (Get-Date).AddSeconds(30)
    while (-not (Test-Path -LiteralPath $Path)) {
        if ((Get-Date) -gt $end) { throw 'Explorer did not finish within 30 seconds.' }
        Start-Sleep -Milliseconds 200
    }
    Start-Sleep -Seconds 1
}

function Copy-WithExplorer([string]$From, [string]$ToFolder, [string]$Expected) {
    $shell = New-Object -ComObject Shell.Application
    # 4 no progress window, 16 yes to all, 1024 no error windows
    $shell.NameSpace($ToFolder).CopyHere($From, 1044)
    Wait-File $Expected
}

function Find-Program([string]$Name, [string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        [void]$script:Skipped.Add("$Name is not installed")
        Write-Host "  $Name is not installed. Its actions are skipped."
        return $null
    }
    $version = (Get-Item -LiteralPath $Path).VersionInfo.ProductVersion
    [void]$script:Programs.Add([ordered]@{
            name = $Name; version = $version; sha256 = (Get-FileHash -LiteralPath $Path).Hash.ToLower()
        })
    $Path
}

function Invoke-Case([string]$Id, [string]$What, [string[]]$Files, [scriptblock]$Action, [switch]$Deleted) {
    # Each case has its own folder, so that no case affects another one.
    $folder = Join-Path $Root $Id
    [void][IO.Directory]::CreateDirectory($folder)
    $problem = $null
    $start = Get-Now
    try { & $Action $folder } catch { $problem = $_.Exception.Message; $script:Failures++ }
    $end = Get-Now
    [void]$script:Cases.Add([ordered]@{
            id = $Id; what = $What; start = $start; end = $end; deleted = [bool]$Deleted
            files = @($Files | ForEach-Object { "/$Id/$_" }); error = $problem
        })
    $state = 'done'
    if ($problem) { $state = "FAILED: $problem" }
    Write-Host ("  {0,-26} {1}" -f $Id, $state)
}

function Invoke-AllCases {
    # Files with old times on another place, as the source for copies and archives.
    $source = Join-Path $OutFolder 'source'
    [void][IO.Directory]::CreateDirectory($source)
    $old = Join-Path $source 'old.txt'
    New-TestFile $old
    Set-OldTimes $old
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zipped = Join-Path $OutFolder 'zipped'
    [void][IO.Directory]::CreateDirectory($zipped)
    foreach ($name in 'one.txt', 'two.txt') {
        New-TestFile (Join-Path $zipped $name)
        Set-OldTimes (Join-Path $zipped $name)
    }
    $zip = Join-Path $OutFolder 'archive.zip'
    [IO.Compression.ZipFile]::CreateFromDirectory($zipped, $zip)
    $cab = Join-Path $OutFolder 'archive.cab'
    Invoke-Tool 'makecab.exe' @($old, $cab)

    # Creating and editing
    Invoke-Case 'create' 'Create a file' 'a.txt' { New-TestFile "$($args[0])\a.txt" }
    Invoke-Case 'create-folder' 'Create a folder' 'sub' { [void][IO.Directory]::CreateDirectory("$($args[0])\sub") }
    Invoke-Case 'create-non-latin' 'Create a file with a non-Latin name' ([string][char]0x65E5 + [char]0x672C + '.txt') {
        New-TestFile ("$($args[0])\" + [char]0x65E5 + [char]0x672C + '.txt')
    }
    Invoke-Case 'edit' 'Create, wait 3 s, append' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"; Start-Sleep 3
        [IO.File]::AppendAllText("$($args[0])\a.txt", 'more')
    }
    Invoke-Case 'overwrite' 'Create, wait 3 s, overwrite by a copy' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"; Start-Sleep 3
        Copy-Item -LiteralPath $old "$($args[0])\a.txt"
    }
    Invoke-Case 'save-by-replace' 'Create, wait 3 s, save like an editor (ReplaceFile)' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"; Start-Sleep 3
        New-TestFile "$($args[0])\new.tmp"
        [IO.File]::Replace("$($args[0])\new.tmp", "$($args[0])\a.txt", [NullString]::Value)
    }
    Invoke-Case 'recreate-at-once' 'Create, wait 3 s, delete, create again at once' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"; Start-Sleep 3
        [IO.File]::Delete("$($args[0])\a.txt"); New-TestFile "$($args[0])\a.txt"
    }
    Invoke-Case 'recreate-later' 'Create, delete, wait 20 s, create again' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"
        [IO.File]::Delete("$($args[0])\a.txt"); Start-Sleep 20; New-TestFile "$($args[0])\a.txt"
    }

    # Copying a file with old times from another disk
    Invoke-Case 'copy-cmd' 'Copy with cmd copy' 'old.txt' {
        Invoke-Tool 'cmd.exe' @('/d', '/c', 'copy', '/b', $old, $args[0])
    }
    Invoke-Case 'copy-powershell' 'Copy with Copy-Item' 'old.txt' { Copy-Item -LiteralPath $old $args[0] }
    Invoke-Case 'copy-explorer' 'Copy with Explorer' 'old.txt' {
        Copy-WithExplorer $old $args[0] "$($args[0])\old.txt"
    }
    Invoke-Case 'copy-robocopy' 'Copy with robocopy, default options' 'old.txt' {
        Invoke-Tool 'robocopy.exe' @($source, $args[0], 'old.txt') 7
    }
    Invoke-Case 'copy-xcopy' 'Copy with xcopy' 'old.txt' {
        Invoke-Tool 'xcopy.exe' @($old, "$($args[0])\", '/y', '/q')
    }
    Invoke-Case 'copy-same-disk' 'Copy a file with old times on the same disk' 'copy.txt' {
        New-TestFile "$($args[0])\first.txt"; Set-OldTimes "$($args[0])\first.txt"
        Copy-Item -LiteralPath "$($args[0])\first.txt" "$($args[0])\copy.txt"
    }

    # Moving and renaming
    Invoke-Case 'move-other-disk' 'Move a file with old times from another disk' 'old.txt' {
        Copy-Item -LiteralPath $old "$source\move.tmp"; Set-OldTimes "$source\move.tmp"
        [IO.File]::Move("$source\move.tmp", "$($args[0])\old.txt")
    }
    Invoke-Case 'move-explorer' 'Move a file with old times from another disk with Explorer' 'moved.txt' {
        Copy-Item -LiteralPath $old "$source\moved.txt"; Set-OldTimes "$source\moved.txt"
        (New-Object -ComObject Shell.Application).NameSpace($args[0]).MoveHere("$source\moved.txt", 1044)
        Wait-File "$($args[0])\moved.txt"
    }
    Invoke-Case 'move-same-disk' 'Create, wait 3 s, move to another folder' 'sub/a.txt' {
        New-TestFile "$($args[0])\a.txt"; [void][IO.Directory]::CreateDirectory("$($args[0])\sub")
        Start-Sleep 3; [IO.File]::Move("$($args[0])\a.txt", "$($args[0])\sub\a.txt")
    }
    Invoke-Case 'rename' 'Create, wait 3 s, rename' 'b.txt' {
        New-TestFile "$($args[0])\a.txt"; Start-Sleep 3
        [IO.File]::Move("$($args[0])\a.txt", "$($args[0])\b.txt")
    }

    # Unpacking
    Invoke-Case 'unzip-powershell' 'Unpack a ZIP with Expand-Archive' @('one.txt', 'two.txt') {
        Expand-Archive -LiteralPath $zip -DestinationPath $args[0]
    }
    Invoke-Case 'unzip-explorer' 'Unpack a ZIP with Explorer' 'one.txt' {
        $shell = New-Object -ComObject Shell.Application
        $item = $shell.NameSpace($zip).Items() | Where-Object { $_.Name -like 'one*' }
        $shell.NameSpace($args[0]).CopyHere($item, 1044)
        Wait-File "$($args[0])\one.txt"
    }
    Invoke-Case 'unzip-tar' 'Unpack a ZIP with tar.exe' @('one.txt', 'two.txt') {
        Invoke-Tool 'tar.exe' @('-xf', $zip, '-C', $args[0])
    }
    Invoke-Case 'unpack-cab' 'Unpack a CAB with expand.exe' 'old.txt' {
        Invoke-Tool 'expand.exe' @($cab, "$($args[0])\old.txt")
    }

    # Programs that are not part of Windows
    $unzip = Find-Program 'unzip (Git for Windows)' "$env:ProgramFiles\Git\usr\bin\unzip.exe"
    if ($unzip) {
        Invoke-Case 'unzip-git' 'Unpack a ZIP with unzip.exe from Git' @('one.txt', 'two.txt') {
            Invoke-Tool $unzip @('-q', $zip, '-d', $args[0])
        }
    }
    $seven = Find-Program '7-Zip' "$env:ProgramFiles\7-Zip\7z.exe"
    if ($seven) {
        $plain7z = Join-Path $OutFolder 'plain.7z'
        $timed7z = Join-Path $OutFolder 'timed.7z'
        $zip7 = Join-Path $OutFolder 'by-7zip.zip'
        $names = @("$zipped\one.txt", "$zipped\two.txt")
        Invoke-Tool $seven (@('a', '-t7z', $plain7z) + $names)
        Invoke-Tool $seven (@('a', '-t7z', '-mtc=on', $timed7z) + $names)
        Invoke-Tool $seven (@('a', '-tzip', $zip7) + $names)
        Invoke-Case '7zip-zip' 'Unpack a ZIP with 7-Zip' @('one.txt', 'two.txt') {
            Invoke-Tool $seven @('x', $zip, "-o$($args[0])")
        }
        Invoke-Case '7zip-own-zip' 'Unpack a ZIP made by 7-Zip with 7-Zip' @('one.txt', 'two.txt') {
            Invoke-Tool $seven @('x', $zip7, "-o$($args[0])")
        }
        Invoke-Case '7zip-7z' 'Unpack a 7z archive, default options' @('one.txt', 'two.txt') {
            Invoke-Tool $seven @('x', $plain7z, "-o$($args[0])")
        }
        Invoke-Case '7zip-7z-created' 'Unpack a 7z archive that stores created times' @('one.txt', 'two.txt') {
            Invoke-Tool $seven @('x', $timed7z, "-o$($args[0])")
        }
    }

    # Changing times
    Invoke-Case 'set-earlier' 'Create, set the created time to 2020' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"; [IO.File]::SetCreationTimeUtc("$($args[0])\a.txt", $OldCreated)
    }
    Invoke-Case 'set-later' 'Create, set the created time 30 days later' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"
        [IO.File]::SetCreationTimeUtc("$($args[0])\a.txt", [DateTime]::UtcNow.AddDays(30))
    }
    Invoke-Case 'set-within-tolerance' 'Create, set the created time 1 s earlier' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"
        $time = [IO.File]::GetCreationTimeUtc("$($args[0])\a.txt")
        [IO.File]::SetCreationTimeUtc("$($args[0])\a.txt", $time.AddSeconds(-1))
    }
    Invoke-Case 'set-just-over' 'Create, set the created time 2.0000001 s earlier' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"
        $time = [IO.File]::GetCreationTimeUtc("$($args[0])\a.txt")
        [IO.File]::SetCreationTimeUtc("$($args[0])\a.txt", $time.AddTicks(-20000001))
    }
    Invoke-Case 'set-modified-only' 'Create, set only the modified time to 2021' 'a.txt' {
        New-TestFile "$($args[0])\a.txt"; [IO.File]::SetLastWriteTimeUtc("$($args[0])\a.txt", $OldModified)
    }
    Invoke-Case 'set-folder' 'Create a folder, set its created time to 2020' 'sub' {
        [void][IO.Directory]::CreateDirectory("$($args[0])\sub")
        [IO.Directory]::SetCreationTimeUtc("$($args[0])\sub", $OldCreated)
    }
    Invoke-Case 'set-then-rename' 'Create, set the created time to 2020, rename' 'b.txt' {
        New-TestFile "$($args[0])\a.txt"; [IO.File]::SetCreationTimeUtc("$($args[0])\a.txt", $OldCreated)
        [IO.File]::Move("$($args[0])\a.txt", "$($args[0])\b.txt")
    }
    Invoke-Case 'set-then-move' 'Create, set the created time to 2020, move to another folder' 'sub/a.txt' {
        New-TestFile "$($args[0])\a.txt"; [IO.File]::SetCreationTimeUtc("$($args[0])\a.txt", $OldCreated)
        [void][IO.Directory]::CreateDirectory("$($args[0])\sub")
        [IO.File]::Move("$($args[0])\a.txt", "$($args[0])\sub\a.txt")
    }
    Invoke-Case 'set-then-hard-link' 'Create, set the created time to 2020, add a hard link' @('a.txt', 'link.txt') {
        New-TestFile "$($args[0])\a.txt"; [IO.File]::SetCreationTimeUtc("$($args[0])\a.txt", $OldCreated)
        [void](New-Item -ItemType HardLink -Path "$($args[0])\link.txt" -Value "$($args[0])\a.txt")
    }
    $links = @('a.txt') + @(1..30 | ForEach-Object { 'a rather long name for hard link number {0:d2}.txt' -f $_ })
    Invoke-Case 'many-hard-links' 'Create, set the created time to 2020, add 30 hard links' $links {
        New-TestFile "$($args[0])\a.txt"; [IO.File]::SetCreationTimeUtc("$($args[0])\a.txt", $OldCreated)
        foreach ($name in $links[1..30]) {
            [void](New-Item -ItemType HardLink -Path "$($args[0])\$name" -Value "$($args[0])\a.txt")
        }
    }
    # Last, so that no later action can reuse its record.
    Invoke-Case 'set-then-delete' 'Create, set the created time to 2020, delete' 'a.txt' -Deleted {
        New-TestFile "$($args[0])\a.txt"; [IO.File]::SetCreationTimeUtc("$($args[0])\a.txt", $OldCreated)
        [IO.File]::Delete("$($args[0])\a.txt")
    }
}

function Get-FinalTimes {
    # What Windows itself says at the end, to compare with the $MFT.
    foreach ($case in $script:Cases) {
        if ($case.deleted -or $case.error) { continue }
        foreach ($file in $case.files) {
            $path = Join-Path $Root $file.TrimStart('/').Replace('/', '\')
            [ordered]@{
                path = $file
                created = [IO.File]::GetCreationTimeUtc($path).ToFileTimeUtc()
                modified = [IO.File]::GetLastWriteTimeUtc($path).ToFileTimeUtc()
            }
        }
    }
}

function New-EmptyVhd([string]$Path) {
    # A fixed VHD is the raw disk followed by one 512-byte footer (Microsoft's
    # "Virtual Hard Disk Image Format Specification"). Numbers are big-endian.
    $footer = New-Object byte[] 512
    function Set-Number([int]$At, [int]$Length, [uint64]$Value) {
        for ($i = $Length - 1; $i -ge 0; $i--) {
            $footer[$At + $i] = [byte]($Value % 256)
            $Value = [uint64](($Value - $Value % 256) / 256)
        }
    }
    [Text.Encoding]::ASCII.GetBytes('conectix').CopyTo($footer, 0)
    Set-Number 8 4 2                       # features: the reserved bit is always set
    Set-Number 12 4 0x10000                # format version 1.0
    for ($i = 16; $i -lt 24; $i++) { $footer[$i] = 255 }   # no further header
    $epoch = New-Object DateTime 2000, 1, 1, 0, 0, 0, ([DateTimeKind]::Utc)
    Set-Number 24 4 ([uint64][Math]::Floor(([DateTime]::UtcNow - $epoch).TotalSeconds))
    [Text.Encoding]::ASCII.GetBytes('crb ').CopyTo($footer, 28)
    Set-Number 32 4 0x10000
    [Text.Encoding]::ASCII.GetBytes('Wi2k').CopyTo($footer, 36)
    Set-Number 40 8 $DiskBytes             # original size
    Set-Number 48 8 $DiskBytes             # current size
    Set-Number 56 2 963                    # cylinders, heads and sectors for 128 MB
    $footer[58] = 16
    $footer[59] = 17
    Set-Number 60 4 2                      # fixed disk
    [Guid]::NewGuid().ToByteArray().CopyTo($footer, 68)
    $sum = 0
    foreach ($byte in $footer) { $sum += $byte }
    Set-Number 64 4 ([uint64](4294967295 - $sum))

    $file = [IO.File]::Open($Path, [IO.FileMode]::CreateNew)
    try {
        $file.SetLength($DiskBytes)
        [void]$file.Seek(0, [IO.SeekOrigin]::End)
        $file.Write($footer, 0, 512)
    }
    finally { $file.Dispose() }
}

function New-TestDisk([string]$Vhd) {
    New-EmptyVhd $Vhd
    [void](Mount-DiskImage -ImagePath $Vhd -NoDriveLetter)
    $script:Attached = $true
    $attachedImage = Get-DiskImage -ImagePath $Vhd
    $number = $attachedImage.Number
    if ($null -eq $number) { throw 'Windows did not give the new disk a number.' }
    $disk = Get-Disk -Number $number
    $isNew = $disk.BusType -eq 'File Backed Virtual' -and $disk.PartitionStyle -eq 'RAW' -and
        $disk.Size -eq $attachedImage.Size -and $disk.Size -le $DiskBytes -and -not $disk.IsBoot -and -not $disk.IsSystem
    if (-not $isNew) { throw "Disk $number is not the new, empty test disk. Nothing was formatted." }

    [void](Initialize-Disk -InputObject $disk -PartitionStyle MBR -PassThru)
    $partition = New-Partition -DiskNumber $number -UseMaximumSize
    [void](Format-Volume -Partition $partition -FileSystem NTFS -NewFileSystemLabel 'SYNTHETIC' -Confirm:$false)
    # The letter comes after formatting, so that Windows does not offer to format it.
    Add-PartitionAccessPath -DiskNumber $number -PartitionNumber $partition.PartitionNumber -AssignDriveLetter
    $letter = (Get-Partition -DiskNumber $number -PartitionNumber $partition.PartitionNumber).DriveLetter
    if (-not $letter) { throw 'The test disk got no drive letter.' }
    "$($letter):\"
}

if ($Practice -and $EmptyDrive) { throw 'Use -Practice or -EmptyDrive, not both.' }
if (-not $Practice) {
    $me = New-Object Security.Principal.WindowsPrincipal ([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Run this as administrator, or use -Practice.'
    }
}
$OutFolder = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutFolder)
if (Test-Path -LiteralPath $OutFolder) { throw 'OutFolder already exists. Give a new folder.' }
[void][IO.Directory]::CreateDirectory($OutFolder)

$script:Attached = $false
$vhd = Join-Path $OutFolder 'test.vhd'
$final = @()
try {
    if ($Practice) {
        $Root = Join-Path $OutFolder 'practice'
        [void][IO.Directory]::CreateDirectory($Root)
    }
    else {
        Write-Host 'Creating the test disk...'
        $Root = New-TestDisk $vhd
    }
    if ($EmptyDrive) {
        $script:Attached = $false   # leave it attached
        Write-Host "Finished. The empty drive is $Root"
        Write-Host "To detach it, as administrator: Dismount-DiskImage -ImagePath '$vhd'"
        return
    }
    Write-Host "Doing the file actions in $Root (about one minute)..."
    Invoke-AllCases
    $final = @(Get-FinalTimes)
    if (-not $Practice) { Write-VolumeCache -DriveLetter $Root.Substring(0, 1) }
}
finally {
    if ($script:Attached) { [void](Dismount-DiskImage -ImagePath $vhd) }
}

$hash = $null
if (-not $Practice) { $hash = (Get-FileHash -LiteralPath $vhd -Algorithm SHA256).Hash.ToLower() }
$windows = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$log = [ordered]@{
    windows_build = "$($windows.CurrentBuild).$($windows.UBR)"
    edition = $windows.EditionID
    powershell = $PSVersionTable.PSVersion.ToString()
    image_sha256 = $hash
    programs = $script:Programs
    skipped = $script:Skipped
    cases = $script:Cases
    final_times = $final
}
$json = ConvertTo-Json $log -Depth 6
[IO.File]::WriteAllText((Join-Path $OutFolder 'actions.json'), $json, (New-Object Text.UTF8Encoding $false))
Write-Host "Finished: $($script:Cases.Count) actions, $($script:Failures) failed. Results are in $OutFolder"
if ($script:Failures) { exit 1 }
