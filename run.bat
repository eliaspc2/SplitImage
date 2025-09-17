@echo off
setlocal EnableExtensions
chcp 65001 >nul

rem ===== Config =====
set "ROOT=%~dp0"
cd /d "%ROOT%"
set "VENV=venv"
set "REQ=requirements.txt"
set "SCRIPT=split_image.py"

rem ===== pasta de entrada =====
if not exist "entrada" (
  mkdir "entrada"
  echo(
  echo Criada a pasta "entrada".
  echo Coloca as imagens nessa pasta e volta a correr o run.bat.
  pause
  exit /b 0
)
rem ===== Python =====
where python >nul 2>&1
if errorlevel 1 (
  echo ERRO: Python nao encontrado. Instala Python 3.12+.
  pause
  exit /b 1
)

rem ===== venv =====
if not exist "%VENV%\Scripts\python.exe" (
  echo A criar venv...
  python -m venv "%VENV%"
  if errorlevel 1 (
    echo ERRO: Falha a criar venv.
    pause
    exit /b 1
  )
)

call "%VENV%\Scripts\activate.bat"
if errorlevel 1 (
  echo ERRO: Nao consegui ativar venv.
  pause
  exit /b 1
)

rem ===== pip/update =====
python -m pip install --upgrade pip wheel setuptools >nul 2>&1

rem ===== requirements =====
if not exist "%REQ%" (
  >"%REQ%" echo Pillow
  >>"%REQ%" echo tqdm
  echo Criado "%REQ%".
  echo A instalar dependencias iniciais...
  pip install -r "%REQ%"
  if errorlevel 1 (
    echo ERRO: Falha a instalar dependencias.
    call "%VENV%\Scripts\deactivate.bat" >nul 2>&1
    pause
    exit /b 1
  )
) else (
  rem Se o venv ja existe e o requirements.txt tambem, assumimos deps ok
  if not exist "%VENV%\Scripts\python.exe" (
    echo A instalar dependencias...
    pip install -r "%REQ%"
    if errorlevel 1 (
      echo ERRO: Falha a instalar dependencias.
      call "%VENV%\Scripts\deactivate.bat" >nul 2>&1
      pause
      exit /b 1
    )
  ) else (
    echo Dependencias ja instaladas, a prosseguir...
  )
)

rem ===== pastas utilitarias =====
if not exist "entrada" mkdir entrada
if not exist "saidas_split" mkdir saidas_split
if not exist "logs" mkdir logs

rem ===== executar =====
if not exist "%SCRIPT%" (
  echo ERRO: Nao encontro %SCRIPT% em %ROOT%
  call "%VENV%\Scripts\deactivate.bat" >nul 2>&1
  pause
  exit /b 1
)

python "%SCRIPT%" %*
set "EC=%ERRORLEVEL%"

call "%VENV%\Scripts\deactivate.bat" >nul 2>&1

echo(
if "%EC%"=="0" (
  echo Concluido com sucesso.
) else (
  echo Terminou com erros ^(codigo %EC%^).
)

pause
exit /b %EC%
