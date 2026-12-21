@echo off
color 0B
cd /d "%~dp0"
echo ===================================================
echo       Iniciando o RescueFormat (Assistente)
echo ===================================================
echo.

echo [0/2] Conferindo dependencias...
where python >nul 2>&1 || (echo [ERRO] Python 3.10+ nao encontrado. Instale em https://www.python.org/downloads/ ou use o executavel RescueFormat.exe. & pause & exit /b 1)
where npm >nul 2>&1 || (echo [ERRO] Node.js 20+ nao encontrado. Instale em https://nodejs.org/ ou use o executavel RescueFormat.exe. & pause & exit /b 1)
python -c "import fastapi, uvicorn, cryptography" 2>nul || python -m pip install -r backend\requirements.txt
if not exist "frontend\node_modules" (cd frontend && call npm install && cd ..)

echo [1/2] Ligando o Motor (Backend Python)...
:: --host 127.0.0.1: o backend so aceita conexoes deste computador
start "RescueFormat - Motor Python" cmd /c "cd backend && python -m uvicorn main:app --host 127.0.0.1 --port 8000"

echo [2/2] Ligando a Interface Visual (Frontend React)...
start "RescueFormat - Interface Web" cmd /c "cd frontend && npm run dev"

echo.
echo Tudo pronto! Os servidores estao rodando em segundo plano.
echo Abrindo o painel no seu navegador...
timeout /t 3 >nul

:: Abre o navegador padrao direto no painel
start http://localhost:5173

exit
