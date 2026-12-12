@echo off
chcp 65001 >nul
title Instalador — PoE 2 Camera Control
cd /d "%~dp0"

echo ============================================================
echo        PoE 2 Camera Control — Instalacao Facil
echo ============================================================
echo.
echo Este instalador vai configurar tudo automaticamente:
echo   1. Gerenciador Python (uv)
echo   2. Dependencias do programa (OpenCV, MediaPipe, vgamepad)
echo   3. Modelo de rastreamento de maos + driver Xbox (ViGEmBus)
echo   4. Atalho clicavel "PoE Control" (sem tela preta)
echo.

:: Adiciona locais padrao do uv no PATH da sessao atual
set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"

:: [1/4] Verifica ou instala o uv
echo [1/4] Verificando gerenciador Python (uv)...
where uv >nul 2>&1
if errorlevel 1 (
    echo       uv nao encontrado. Instalando automaticamente...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"
    where uv >nul 2>&1
    if errorlevel 1 (
        echo.
        echo [ERRO] Nao foi possivel instalar o uv automaticamente.
        echo Verifique sua conexao com a internet e tente novamente.
        pause
        exit /b 1
    )
)
echo       OK!

:: [2/4] Instala Python 3.12 e todas as bibliotecas no ambiente isolado (.venv)
echo.
echo [2/4] Baixando Python e bibliotecas (pode levar ~1 minuto na primeira vez)...
set "VGAMEPAD_SKIP_VIGEMBUS_INSTALL=true"
uv sync
if errorlevel 1 (
    echo.
    echo [ERRO] Falha ao instalar dependencias.
    pause
    exit /b 1
)
echo       OK!

:: [3/4] Baixa modelo de maos do MediaPipe e verifica driver ViGEmBus
echo.
echo [3/4] Verificando modelo de visao e driver do controle virtual (ViGEmBus)...
echo       (Se abrir o instalador do ViGEmBus, clique em Sim / Avancar para instalar.)
uv run poe-control --setup-assets
if errorlevel 1 (
    echo.
    echo [AVISO] O instalador do driver ViGEmBus foi cancelado ou falhou.
    echo         Voce pode instala-lo depois rodando: uv run poe-control --install-driver
)

:: [4/4] Cria atalhos clicaveis com icone proprio
echo.
echo [4/4] Criando atalho clicavel "PoE Control"...
uv run poe-control --create-shortcut

choice /C SN /M "Deseja tambem criar um atalho na Area de Trabalho"
if errorlevel 2 goto :skip_desktop
if errorlevel 1 (
    uv run poe-control --create-desktop-shortcut
)
:skip_desktop

echo.
echo ============================================================
echo   INSTALACAO CONCLUIDA COM SUCESSO!
echo ============================================================
echo.
echo Para usar, basta dar duplo clique em "PoE Control"
echo (nao precisa abrir terminal!).
echo.
echo Atalhos dentro do jogo:
echo   F5  - Mover / Travar posicao da HUD
echo   F6  - Esconder HUD em 4 fases (Tudo / Bussola / Maos / Nada)
echo   F7  - Ressincronizar modo Combate / Inventario
echo   F8  - Calibrar centro das maos
echo   F9  - Pausar / Retomar
echo   F10 - Sair
echo.

choice /C SN /M "Deseja abrir o PoE Control agora"
if errorlevel 2 goto :end
if errorlevel 1 (
    start "" "%~dp0PoE Control.lnk"
)

:end
echo.
pause
