@echo off
chcp 65001 >nul
echo === RescueFormat: reinstalando programas pelo winget ===
winget import -i "%~dp0programas.json" --ignore-unavailable --ignore-versions --accept-package-agreements --accept-source-agreements
echo.
echo Programas que nao estao no winget aparecem na lista "Baixar manualmente" do RescueFormat.
pause
