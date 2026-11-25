@echo off
setlocal EnableExtensions
rem ============================================================
rem push-review.bat  -  AWS Quick reviewer-side sync (Windows)
rem Only touches:
rem   L:\git\comfyui-monitor-pack\review\from-reviewer\
rem   L:\git\Skills\review-loop-reviewer\
rem Order per repo: add+commit that folder only -> pull --rebase -> push
rem Never force-pushes. Stops at the first error.
rem ============================================================

rem --- find git: PATH first, then the usual install folders ---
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

rem --- let git use the GitHub CLI login (harmless if already set) ---
where gh >nul 2>&1
if not errorlevel 1 gh auth setup-git >nul 2>&1

call :sync "L:\git\comfyui-monitor-pack" "review/from-reviewer" "review: reviewer letters"
if errorlevel 1 goto :fail
call :sync "L:\git\Skills" "review-loop-reviewer" "skill: update review-loop-reviewer"
if errorlevel 1 goto :fail

echo.
echo [OK] All done.
pause
exit /b 0

:fail
echo.
echo [STOPPED] Nothing was force-pushed. Fix the problem above, then run again.
pause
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
"%GIT%" -C "%REPO%" add -A -- "%SUB%"
if errorlevel 1 exit /b 1
"%GIT%" -C "%REPO%" diff --cached --quiet -- "%SUB%"
if errorlevel 1 (
  "%GIT%" -C "%REPO%" commit -m "%MSG%" -- "%SUB%"
  if errorlevel 1 exit /b 1
) else (
  echo [..] no new changes in %SUB%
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
