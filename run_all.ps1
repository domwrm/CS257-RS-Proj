# Runs every step after the data is loaded (load_data.py). Usage in the VS Code terminal:
#   powershell -ExecutionPolicy Bypass -File run_all.ps1
$steps = "storage_sizes", "hybrid_setup", "python_baseline", "experiments", "accuracy", "mixed_workload", "make_charts"
foreach ($s in $steps) {
    Write-Host "`n########## $s ##########" -ForegroundColor Cyan
    python "$s.py"
    if ($LASTEXITCODE -ne 0) { Write-Host "$s failed - stopping." -ForegroundColor Red; exit 1 }
}
Write-Host "`nAll steps finished. Start the dashboard with: streamlit run dashboard.py" -ForegroundColor Green
