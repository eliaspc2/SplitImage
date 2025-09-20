@echo off
setlocal EnableExtensions
chcp 65001 >nul
rem ===== Config =====
set "ROOT=%~dp0"
cd /d "%ROOT%"
set "VENV=venv"
set "REQ=requirements.txt"
set "SCRIPT=split_image.py"

echo ==============================================
echo    SplitImage - Versao Melhorada
echo ==============================================

rem ===== Pasta de entrada =====
if not exist "entrada" (
    mkdir "entrada"
    echo.
    echo Criada a pasta "entrada".
    echo Coloca as imagens nessa pasta e volta a correr o run.bat.
    echo.
    pause
    exit /b 0
)

rem ===== Verificar se há imagens =====
dir /b "entrada\*.png" "entrada\*.jpg" "entrada\*.jpeg" "entrada\*.webp" "entrada\*.bmp" "entrada\*.tif" "entrada\*.tiff" >nul 2>&1
if errorlevel 1 (
    echo.
    echo AVISO: Nenhuma imagem encontrada em "entrada\"
    echo Formatos suportados: PNG, JPG, JPEG, WEBP, BMP, TIF, TIFF
    echo.
    choice /C SN /M "Continuar mesmo assim? (S=Sim, N=Sair)"
    if errorlevel 2 exit /b 0
    echo.
)

rem ===== Python =====
echo Verificando Python...
where python >nul 2>&1
if errorlevel 1 (
    echo ERRO: Python nao encontrado. Instala Python 3.8+.
    echo Download: https://www.python.org/downloads/
    pause
    exit /b 1
)

rem Verificar versão Python
for /f "tokens=2" %%v in ('python --version 2^>^&1') do set "PY_VER=%%v"
echo Python encontrado: %PY_VER%

rem ===== Virtual Environment =====
if not exist "%VENV%\Scripts\python.exe" (
    echo Criando ambiente virtual...
    python -m venv "%VENV%"
    if errorlevel 1 (
        echo ERRO: Falha ao criar ambiente virtual.
        echo Verifica se tens permissoes ou espaco em disco suficiente.
        pause
        exit /b 1
    )
    echo ✓ Ambiente virtual criado
)

echo Ativando ambiente virtual...
call "%VENV%\Scripts\activate.bat"
if errorlevel 1 (
    echo ERRO: Nao consegui ativar ambiente virtual.
    echo Tenta apagar a pasta "%VENV%" e correr novamente.
    pause
    exit /b 1
)

rem ===== Pip upgrade =====
echo Atualizando pip...
python -m pip install --upgrade pip wheel setuptools --quiet
if errorlevel 1 (
    echo AVISO: Falha ao atualizar pip, mas continuando...
)

rem ===== Requirements =====
if not exist "%REQ%" (
    echo Criando %REQ%...
    >"%REQ%" echo # Dependencias do SplitImage
    >>"%REQ%" echo Pillow>=10.0.0
    >>"%REQ%" echo tqdm>=4.64.0
    echo ✓ Arquivo %REQ% criado
)

echo Verificando dependencias...
pip check >nul 2>&1
if errorlevel 1 (
    echo Instalando/atualizando dependencias...
    pip install -r "%REQ%" --upgrade
    if errorlevel 1 (
        echo ERRO: Falha ao instalar dependencias.
        echo Verifica conexao com internet e tenta novamente.
        call "%VENV%\Scripts\deactivate.bat" >nul 2>&1
        pause
        exit /b 1
    )
    echo ✓ Dependencias instaladas
) else (
    echo ✓ Dependencias OK
)

rem ===== Verificar dependencias especificas =====
python -c "import PIL, tqdm; print('✓ Todas as dependencias disponiveis')" 2>nul
if errorlevel 1 (
    echo ERRO: Dependencias em falta. Reinstalando...
    pip install --force-reinstall -r "%REQ%"
    if errorlevel 1 (
        echo ERRO: Falha critica nas dependencias.
        call "%VENV%\Scripts\deactivate.bat" >nul 2>&1
        pause
        exit /b 1
    )
)

rem ===== Pastas utilitarias =====
if not exist "entrada" mkdir "entrada"
if not exist "saidas_split" mkdir "saidas_split"
if not exist "logs" mkdir "logs"

rem ===== Verificar script =====
if not exist "%SCRIPT%" (
    echo ERRO: Script principal nao encontrado: %SCRIPT%
    echo Verifica se o arquivo existe em %ROOT%
    call "%VENV%\Scripts\deactivate.bat" >nul 2>&1
    pause
    exit /b 1
)

rem ===== Executar =====
echo.
echo ==============================================
echo Iniciando %SCRIPT%...
echo ==============================================
echo.

python "%SCRIPT%" %*
set "EC=%ERRORLEVEL%"

call "%VENV%\Scripts\deactivate.bat" >nul 2>&1

echo.
echo ==============================================
if "%EC%"=="0" (
    echo ✓ Concluido com sucesso!
    echo As imagens processadas estao em "saidas_split\"
    echo Logs disponiveis em "logs\"
) else if "%EC%"=="130" (
    echo ⚠ Interrompido pelo utilizador
) else (
    echo ✗ Terminou com erros ^(codigo %EC%^)
    echo Verifica os logs em "logs\run_split.log"
)
echo ==============================================
echo.

rem ===== Menu final =====
if "%EC%"=="0" (
    choice /C AVS /M "Abrir pasta de saidas (A), Ver logs (V), ou Sair (S)?"
    if errorlevel 3 goto :end
    if errorlevel 2 (
        if exist "logs\run_split.log" (
            notepad "logs\run_split.log"
        ) else (
            echo Arquivo de log nao encontrado
            pause
        )
        goto :end
    )
    if errorlevel 1 (
        if exist "saidas_split" (
            start "" "saidas_split"
        ) else (
            echo Pasta de saidas nao encontrada
            pause
        )
    )
) else (
    pause
)

:end
exit /b %EC%