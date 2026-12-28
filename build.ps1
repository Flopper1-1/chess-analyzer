$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m pip install PySide6 chess certifi pyinstaller
if (Test-Path "build") {
    Remove-Item -Recurse -Force "build"
}
python -m PyInstaller --clean --noconfirm --onefile --windowed --name "Holly's Chess Analyzer" --icon icon.ico --add-data "icon.ico;." `
  --collect-data certifi `
  --add-binary "assets\stockfish.exe;assets" `
  --add-data "assets\openings;assets\openings" `
  --add-data "LICENSES;LICENSES" --add-data "assets\icons;assets\icons" --add-data "assets\annotations;assets\annotations" `
  --add-data "assets\app_icons;assets\app_icons" --add-data "assets\fluent.png;assets" `
  --add-data "assets\pieces;assets\pieces" `
  --add-data "assets\backgrounds;assets\backgrounds" `
  --add-data "assets\sounds;assets\sounds" `
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets `
  --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtPdf `
  main.py
try {
    Copy-Item "dist\Holly's Chess Analyzer.exe" "$env:USERPROFILE\Downloads\Holly's Chess Analyzer.exe" -Force
} catch {
    Write-Warning "Could not overwrite $env:USERPROFILE\Downloads\Holly's Chess Analyzer.exe (file is currently running)."
}
