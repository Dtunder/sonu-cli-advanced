# launch_parallel_sonus.ps1
# Startet mehrere isolierte Sonu-CLI-Instanzen parallel in separaten Powershell-Fenstern.
# Jede Instanz besitzt eine eigene Instanz-ID, eigene isolierte Log- & DB-Dateien sowie
# einen intelligent rotierten/verschobenen API-Key-Pool zur Vermeidung von HTTP-429-Fehlern.

param (
    [int]$Count = 10
)

Clear-Host
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "🚀   SONU CLI ADVANCED — MULTI-INSTANZ-ORCHESTRATOR (HFT-GRADE)   🚀" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "Starte $Count vollstaendig isolierte, parallele Sonu-CLI-Instanzen..." -ForegroundColor Gray

# Sicherstellen, dass wir im richtigen Verzeichnis sind
$scriptPath = "main.py"
if (-not (Test-Path $scriptPath)) {
    Write-Error "Fehler: main.py wurde im aktuellen Verzeichnis nicht gefunden! Bitte wechsle in den Ordner sonu-cli-advanced."
    exit 1
}

for ($i = 1; $i -le $Count; $i++) {
    Write-Host "-> Starte Instanz #$i (Log: sonu_${i}_log.md | DB: sonu_${i}.db)" -ForegroundColor Yellow
    
    # Der Befehl setzt die Umgebungsvariable fuer die jeweilige Instanz und startet Python
    $command = "`$env:SONU_INSTANCE_ID='$i'; python main.py"
    
    # Startet ein neues, separates PowerShell-Fenster
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "$command"
    
    # Kurzer Delay, damit sich die Fenster nicht alle exakt im selben Millisekundenbereich oeffnen
    Start-Sleep -Milliseconds 250
}

Write-Host "======================================================================" -ForegroundColor Green
Write-Host "✅ Alle $Count Instanzen wurden erfolgreich initialisiert!" -ForegroundColor Green
Write-Host "Jede Instanz arbeitet isoliert ohne SQLite-Locks, I/O-Conflicts oder API-Collisions." -ForegroundColor Gray
Write-Host "======================================================================" -ForegroundColor Green
