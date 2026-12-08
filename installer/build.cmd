@echo off
rem Builds dist\SummarEase (the app folder) and dist\installer\SummarEase-Setup.exe. Run from anywhere.
rem Needs: the project's .venv with requirements-dev.txt, the models fetched (tools.fetch_ocr_models,
rem tools.fetch_llm_model) and Inno Setup 6 (winget install JRSoftware.InnoSetup).
setlocal
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m PyInstaller installer\summarease.spec --noconfirm --distpath dist --workpath build || exit /b 1
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (echo Inno Setup 6 not found: the app folder is in dist\SummarEase. & exit /b 1)
"%ISCC%" installer\summarease.iss || exit /b 1
echo Done: dist\installer
