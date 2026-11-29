@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul 2>&1
rem ============================================================
rem push-review.bat  -  Reviewer-side multi-repo sync (Windows)
rem
rem Usage 1 (single repo via CLI or drag-and-drop folder onto this .bat):
rem   push-review.bat "C:\git\my-project"
rem   push-review.bat "C:\git\my-project" "review/from-reviewer" "review: reviewer letters"
rem
rem Usage 2 (double-click, no args):
rem   - If push-repos.txt exists next to this script, syncs every listed repo.
rem     Format per line: repo_path|subdir|commit_msg  (lines starting with # are ignored)
rem   - If push-repos.txt does NOT exist, prompts you to paste or drag-and-drop
rem     a repo folder path to sync immediately.
rem
rem Safety:
rem   1. Refuses detached HEAD.
rem   2. Pulls (--rebase --autostash) BEFORE committing to catch remote number collisions.
rem   3. If Python is available and subdir is review/from-reviewer, runs preflight_letter.py
rem      --check-dir on new/modified letters and blocks duplicate numbers before commit/push.
rem   4. Only stages/commits the specified subdir. Never force-pushes.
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

rem --- optional python for preflight & collision check ---
set "PY="
where python >nul 2>&1
if not errorlevel 1 set "PY=python"
if not defined PY (
  where py >nul 2>&1
  if not errorlevel 1 set "PY=py -3"
)

rem --- let git use GitHub CLI login if available ---
where gh >nul 2>&1
if not errorlevel 1 gh auth setup-git >nul 2>&1

rem --- Mode 1: CLI arguments (or drag-and-drop folder) provided ---
if not "%~1"=="" (
  call :sync_entry "%~1" "%~2" "%~3"
  if errorlevel 1 goto :fail
  goto :ok
)

rem --- Mode 2: no args -> use push-repos.txt if present, else prompt interactively ---
if not exist "%CONFIG_FILE%" (
  echo.
  echo [INFO] No push-repos.txt found at: %CONFIG_FILE%
  echo        Tip: you can drag a project folder onto push-review.bat, or run:
  echo             push-review.bat "C:\git\your-project"
  echo.
  set "INPUT_REPO="
  set /p "INPUT_REPO=Paste or drag-and-drop repo folder path here (Enter to cancel): "
  if not defined INPUT_REPO (
    echo [CANCELLED] No repo path entered.
    goto :fail
  )
  call :strip_quotes_and_sync
  if errorlevel 1 goto :fail
  goto :ok
)

set "SYNC_COUNT=0"
for /f "usebackq eol=# tokens=1,2,3 delims=|" %%A in ("%CONFIG_FILE%") do (
  call :process_config_line "%%A" "%%B" "%%C"
  if errorlevel 1 goto :fail
)

if "%SYNC_COUNT%"=="0" (
  echo [WARN] No active repo entries found in %CONFIG_FILE%.
) else (
  echo.
  echo [INFO] Synced %SYNC_COUNT% repo(s) listed in push-repos.txt.
  echo        If your target project is not listed above, pass its path directly:
  echo        push-review.bat "C:\git\your-project"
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

:strip_quotes_and_sync
for /f "delims=" %%Q in ("%INPUT_REPO%") do set "CLEAN_REPO=%%~Q"
call :sync_entry "%CLEAN_REPO%" "" ""
exit /b %errorlevel%

:process_config_line
set "RAW_REPO=%~1"
set "RAW_SUB=%~2"
set "RAW_MSG=%~3"
for /f "tokens=*" %%R in ("%RAW_REPO%") do set "RAW_REPO=%%R"
if "%RAW_REPO%"=="" exit /b 0
if "%RAW_REPO:~0,1%"=="#" exit /b 0
set /a SYNC_COUNT+=1
call :sync_entry "%RAW_REPO%" "%RAW_SUB%" "%RAW_MSG%"
exit /b %errorlevel%

:sync_entry
set "REPO=%~1"
set "SUB=%~2"
set "MSG=%~3"
if "%SUB%"=="" set "SUB=review/from-reviewer"
if "%MSG%"=="" set "MSG=review: reviewer letters"

echo.
echo ===== %REPO%  [%SUB%] =====
if not exist "%REPO%\.git" (
  echo [ERROR] not a git repo: %REPO%
  exit /b 1
)

rem Guard against detached HEAD
"%GIT%" -C "%REPO%" symbolic-ref -q HEAD >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Repository is in detached HEAD state. Checkout a branch before pushing: %REPO%
  exit /b 1
)

rem Step 1: pull remote updates FIRST to detect number collisions before committing
"%GIT%" -C "%REPO%" pull --rebase --autostash
if errorlevel 1 (
  echo [ERROR] pull failed. If a rebase is stuck, run: git -C "%REPO%" rebase --abort
  exit /b 1
)

if not exist "%REPO%\%SUB%" (
  echo [WARN] folder not found yet, skipping add/commit: %REPO%\%SUB%
  goto :do_push
)

rem Step 2: preflight + duplicate-number check when syncing review/from-reviewer
if /i "%SUB%"=="review/from-reviewer" (
  if defined PY (
    if exist "%SCRIPT_DIR%preflight_letter.py" (
      %PY% "%SCRIPT_DIR%preflight_letter.py" "%REPO%" --check-dir "%SUB%" --git "%GIT%"
      if errorlevel 1 (
        echo [ERROR] Preflight or duplicate-number check failed. Nothing was committed or pushed.
        exit /b 1
      )
    )
  ) else (
    echo [WARN] Python not found; skipping automatic preflight and collision check.
  )
)

rem Step 3: stage and commit ONLY the specified subdir
"%GIT%" -C "%REPO%" add -A -- "%SUB%"
if errorlevel 1 exit /b 1
"%GIT%" -C "%REPO%" diff --cached --quiet -- "%SUB%"
if errorlevel 1 (
  "%GIT%" -C "%REPO%" commit -m "%MSG%" -- "%SUB%"
  if errorlevel 1 exit /b 1
) else (
  echo [..] no new changes in %SUB%
)

:do_push
"%GIT%" -C "%REPO%" push
if errorlevel 1 (
  echo [ERROR] push failed.
  exit /b 1
)
"%GIT%" -C "%REPO%" log --oneline -3
exit /b 0
