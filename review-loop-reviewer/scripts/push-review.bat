@echo off
setlocal EnableExtensions EnableDelayedExpansion
rem ============================================================
rem push-review.bat  -  Reviewer-side multi-repo sync (Windows)
rem
rem Usage 1 (single repo via CLI):
rem   push-review.bat "L:\git\my-project"
rem   push-review.bat "L:\git\my-project" "review/from-reviewer" "review: reviewer letters"
rem
rem Usage 2 (double-click, no args):
rem   Reads repo list from push-repos.txt next to this script
rem   Format per line: repo_path|subdir|commit_msg  (lines starting with # are ignored)
rem
rem Safety:
rem   Only stages/commits the specified subdir -> pull --rebase --autostash -> push
rem   Never force-pushes. Stops at the first error.
rem ============================================================

set "SCRIPT_DIR=%~dp0"
set "CONFIG_FILE=%SCRIPT_DIR%push-repos.txt"

rem --- find git: PATH first, then usual install folders ---
set "GIT=git"
where git >nul 2>&1
if errorlevel 1 set "GIT="
if not defined GIT if exist "%ProgramFiles%\Git\cmd\git.exe" set "GIT=%ProgramFiles%\Git\cmd\git.exe"
if not defined GIT if exist "%ProgramFiles(x86)%\Git\cmd\git.exe" set "GIT=%ProgramFiles(x86)%\Git\cmd\git.exe"
if not defined GIT if exist "%LOCALAPPDATA%\Programs\Git\cmd\git.exe" set "GIT=%LOCALAPPDATA%\Programs\Git\cmd\git.exe"
if not defined GIT (
  echo [ERROR] git.exe not found. Install Git for Windows: https://git-scm.com/download/win
  goto :fail
)
echo [..] using git: %GIT%
"%GIT%" --version

rem --- let git use GitHub CLI login if available ---
where gh >nul 2>&1
if not errorlevel 1 gh auth setup-git >nul 2>&1

rem --- Mode 1: CLI arguments provided ---
if not "%~1"=="" (
  set "ARG_REPO=%~1"
  set "ARG_SUB=%~2"
  set "ARG_MSG=%~3"
  if "!ARG_SUB!"=="" set "ARG_SUB=review/from-reviewer"
  if "!ARG_MSG!"=="" set "ARG_MSG=review: reviewer letters"
  call :sync "!ARG_REPO!" "!ARG_SUB!" "!ARG_MSG!"
  if errorlevel 1 goto :fail
  goto :ok
)

rem --- Mode 2: read push-repos.txt ---
if not exist "%CONFIG_FILE%" (
  echo [ERROR] No repo argument given and config file not found: %CONFIG_FILE%
  echo         Copy push-repos.txt.example to push-repos.txt and list your repos,
  echo         or run via CLI: push-review.bat "L:\git\your-repo"
  goto :fail
)

set "SYNC_COUNT=0"
for /f "usebackq tokens=1,2,3 delims=|" %%A in ("%CONFIG_FILE%") do (
  set "LINE_REPO=%%A"
  if not "!LINE_REPO!"=="" (
    if not "!LINE_REPO:~0,1!"=="#" (
      set "LINE_SUB=%%B"
      set "LINE_MSG=%%C"
      if "!LINE_SUB!"=="" set "LINE_SUB=review/from-reviewer"
      if "!LINE_MSG!"=="" set "LINE_MSG=review: reviewer letters"
      set /a SYNC_COUNT+=1
      call :sync "!LINE_REPO!" "!LINE_SUB!" "!LINE_MSG!"
      if errorlevel 1 goto :fail
    )
  )
)

if "%SYNC_COUNT%"=="0" (
  echo [WARN] No active repo entries found in %CONFIG_FILE%.
)

:ok
echo.
echo [OK] All done.
if "%~1"=="" pause
exit /b 0

:fail
echo.
echo [STOPPED] Nothing was force-pushed. Fix the problem above, then run again.
if "%~1"=="" pause
exit /b 1

:sync
set "REPO=%~1"
set "SUB=%~2"
set "MSG=%~3"
echo.
echo ===== %REPO%  [%SUB%] =====
if not exist "%REPO%\.git" (
  echo [ERROR] not a git repo: %REPO%
  exit /b 1
)
if not exist "%REPO%\%SUB%" (
  echo [WARN] folder not found yet, skipping add/commit: %REPO%\%SUB%
) else (
  "%GIT%" -C "%REPO%" add -A -- "%SUB%"
  if errorlevel 1 exit /b 1
  "%GIT%" -C "%REPO%" diff --cached --quiet -- "%SUB%"
  if errorlevel 1 (
    "%GIT%" -C "%REPO%" commit -m "%MSG%" -- "%SUB%"
    if errorlevel 1 exit /b 1
  ) else (
    echo [..] no new changes in %SUB%
  )
)
"%GIT%" -C "%REPO%" pull --rebase --autostash
if errorlevel 1 (
  echo [ERROR] pull failed. If a rebase is stuck, run: git -C "%REPO%" rebase --abort
  exit /b 1
)
"%GIT%" -C "%REPO%" push
if errorlevel 1 (
  echo [ERROR] push failed.
  exit /b 1
)
"%GIT%" -C "%REPO%" log --oneline -3
exit /b 0
