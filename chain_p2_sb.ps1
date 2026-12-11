# Crack detection -> ODM 3D -> 3D projection, chained as one detached job.
param([int]$WaitPid = 0)
Set-Location $PSScriptRoot
$status = Join-Path $PSScriptRoot "results\chain_status.log"
function Log($m) { "$(Get-Date -Format 'HH:mm:ss') $m" | Out-File $status -Append -Encoding utf8 }

if ($WaitPid) {
    Log "waiting for crack run (pid $WaitPid)"
    while (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 15 }
}
Log "crack run finished"

Log "ODM start"
& cmd.exe /c C:\odm_projects\run_hc_p2_sb.bat
Log "ODM exit $LASTEXITCODE"

$mesh = "C:\odm_projects\hc_p2_sb\odm_meshing\odm_mesh.ply"
if (Test-Path $mesh) {
    Log "3D projection start"
    $env:PYTHONIOENCODING = "utf-8"
    & "$env:USERPROFILE\.venvs\crack\Scripts\python.exe" project_to_3d.py results\HC-P2-SB\HC-P2-SB_cracks.json C:\odm_projects\hc_p2_sb *> results\HC-P2-SB_3d.log
    Log "3D projection exit $LASTEXITCODE"
} else {
    Log "ODM mesh missing - skip projection"
}
Log "DONE"
