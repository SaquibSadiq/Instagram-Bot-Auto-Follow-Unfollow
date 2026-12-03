@echo off
title Instagram Bot Hub
cd /d "%~dp0"

echo ========================================
echo Checking folders and required files...
echo ========================================

if not exist "%~dp0universal data" mkdir "%~dp0universal data"

if not exist "%~dp0result-follow" mkdir "%~dp0result-follow"
if not exist "%~dp0result-follow\success.txt" type nul > "%~dp0result-follow\success.txt"
if not exist "%~dp0result-follow\failed.txt" type nul > "%~dp0result-follow\failed.txt"
if not exist "%~dp0result-follow\blacklist.txt" (
    echo # Paste usernames or URLs you NEVER want to follow below this line:> "%~dp0result-follow\blacklist.txt"
)

if not exist "%~dp0result-unfollow" mkdir "%~dp0result-unfollow"
if not exist "%~dp0result-unfollow\success.txt" type nul > "%~dp0result-unfollow\success.txt"
if not exist "%~dp0result-unfollow\failed.txt" type nul > "%~dp0result-unfollow\failed.txt"
if not exist "%~dp0result-unfollow\whitelist.txt" (
    echo # Paste usernames or URLs you NEVER want to unfollow below this line:> "%~dp0result-unfollow\whitelist.txt"
)

echo.
echo ========================================
echo Launching Instagram Bot Hub...
echo ========================================
echo.

if not exist "%~dp0insta_bot.py" (
    echo ERROR: insta_bot.py not found in "%~dp0"
    pause
    exit /b 1
)

python -c "import selenium" 2>nul
if errorlevel 1 (
    echo Installing missing dependencies from requirements.txt...
    pip install -r "%~dp0requirements.txt"
)

python "%~dp0insta_bot.py"

echo.
echo ========================================
echo Script has finished running.
echo ========================================
pause
