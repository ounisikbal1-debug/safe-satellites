@echo off
chcp 65001 >nul
title SAFE PME Express 2.0 - Suite Complete PME Tunisie (Port 8006)
cls
echo ===============================================================================
echo   SAFE PME Express 2.0 - Suite Complete Entreprises Tunisiennes
echo   38 Modules : Ventes, Achats, Stock, Paie, Compta, TVA, Fiscalite, e-Fatoura
echo   Port Dedie : 8006 ^| 100%% Conforme Fiscalite & Normes Tunisiennes (TND)
echo ===============================================================================
echo.
cd /d "%~dp0"

echo [1/2] Verification de l'environnement Python...
python -c "import fastapi, uvicorn" >nul 2>&1
if errorlevel 1 (
    echo Installation rapide des dependances requises...
    python -m pip install --quiet fastapi uvicorn pydantic python-multipart
)

echo [2/2] Demarrage du serveur autonome SAFE PME Express sur le port 8006...
echo.
echo    Interface Web : http://localhost:8006
echo    (L'interface s'ouvrira automatiquement des que le serveur sera operationnel)
echo    (Appuyez sur Ctrl+C pour arreter le serveur)
echo.
python standalone_pme_server.py
if errorlevel 1 (
    echo.
    echo [ERREUR] Impossible de lancer le serveur autonome SAFE PME Express.
    pause
)
