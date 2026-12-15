@echo off
rem Doble clic: prueba de 5 imagenes con el agente de Flow, una sola peticion.
rem Pasa --clean para borrar las salidas de la prueba anterior.
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
  echo No encuentro .venv. Ejecuta start.bat una vez para crear el entorno.
  pause
  exit /b 1
)

.venv\Scripts\python.exe tools\flow_test.py %*
set "CODE=%ERRORLEVEL%"
echo.
if not "%CODE%"=="0" (
  echo La prueba termino con errores ^(codigo %CODE%^).
) else (
  echo Listo: mira prueba_flow\images
)
pause
exit /b %CODE%
