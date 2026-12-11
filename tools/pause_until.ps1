# Pause one process (suspend all its threads) until another job is gone, then resume it. (2026-11-17)
#   Why: on this 16 GB PC two SfM reconstructions + detection can run out of memory. Instead of killing the newer job
#        (and redoing its step), it is paused while the older, nearly finished one completes.
#   powershell -File pause_until.ps1 -SuspendPid 1234 -UntilGoneRegex "sfm_only\.py.+hc_p2_nb.+--join-pass" [-MaxMinutes 40] [-Log <file>]
#   - suspends at once; resumes when no python.exe command line matches the regex any more, or after MaxMinutes
#   - launched detached (WMI) so that it still resumes the process if the Claude window is closed
param([Parameter(Mandatory = $true)][int]$SuspendPid, [Parameter(Mandatory = $true)][string]$UntilGoneRegex,
      [int]$MaxMinutes = 40, [string]$Log = "C:\odm_projects\sfm\sfm_others_1117.log")
Add-Type -Namespace Native -Name Nt -MemberDefinition @'
[DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr handle);
[DllImport("ntdll.dll")] public static extern int NtResumeProcess(IntPtr handle);
'@
function Note($m) { Add-Content -Path $Log -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) -Encoding utf8 }
try { $p = Get-Process -Id $SuspendPid -ErrorAction Stop } catch { Note "pause_until: PID $SuspendPid not found - nothing to do"; exit 1 }
$rc = [Native.Nt]::NtSuspendProcess($p.Handle)
Note "pause_until (PID $PID): suspended PID $SuspendPid ($($p.ProcessName), return code $rc) until no python matches '$UntilGoneRegex' (max $MaxMinutes min) - memory was short"
$t0 = Get-Date; $why = "timeout ($MaxMinutes min)"
while (((Get-Date) - $t0).TotalMinutes -lt $MaxMinutes) {
    Start-Sleep -Seconds 20
    if (-not (Get-Process -Id $SuspendPid -ErrorAction SilentlyContinue)) { Note "pause_until: PID $SuspendPid is gone (killed by a guard?) - stop waiting"; exit 0 }
    if (-not (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match $UntilGoneRegex })) { $why = "the other job is gone"; break }
}
try { $p = Get-Process -Id $SuspendPid -ErrorAction Stop; $rc = [Native.Nt]::NtResumeProcess($p.Handle); Note "pause_until: resumed PID $SuspendPid (return code $rc) - $why, paused $([math]::Round(((Get-Date) - $t0).TotalMinutes, 1)) min" }
catch { Note "pause_until: PID $SuspendPid not found at resume time" }
