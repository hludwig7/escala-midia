@echo off
rem Abre o Hub da Escala de Midia. Basta dar dois cliques neste arquivo.
rem Na primeira vez, cria o ambiente (.venv) e instala as dependencias.
setlocal
title Hub da Escala de Midia
cd /d "%~dp0"

set "PYTHON=.venv\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo Primeira execucao: preparando o ambiente. Isso pode levar alguns minutos...
    where python >nul 2>nul
    if errorlevel 1 (
        echo.
        echo Python nao encontrado. Instale o Python 3.10 ou superior em
        echo https://www.python.org/downloads/ e marque a opcao
        echo "Add python.exe to PATH" durante a instalacao.
        goto erro
    )
    python -m venv .venv
    if errorlevel 1 goto erro
)

"%PYTHON%" -c "import flask, openpyxl" >nul 2>nul
if errorlevel 1 (
    echo Instalando dependencias...
    "%PYTHON%" -m pip install -r requirements.txt
    if errorlevel 1 goto erro
)

echo Abrindo o hub. Deixe esta janela aberta enquanto usar; feche-a para encerrar.
echo.
"%PYTHON%" hub.py %*
if errorlevel 1 goto erro
exit /b 0

:erro
echo.
echo Nao foi possivel abrir o hub. Veja a mensagem acima.
pause
exit /b 1
