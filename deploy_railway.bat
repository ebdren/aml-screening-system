@echo off
cd /d "%~dp0"
title AML demo - deploy
if not exist Dockerfile (
  echo Dockerfile was not found. Extract the whole zip first, then run this file from the aml-demo folder.
  pause
  exit /b 1
)
echo.
echo [1/2] Linking to Railway: aml-demo / production
call railway link --project aml-demo --environment production --service aml-demo
if errorlevel 1 (
  echo.
  echo Linking failed. Nothing was uploaded. Take a photo of this window.
  pause
  exit /b 1
)
echo.
echo [2/2] Uploading. This takes a few minutes. Do not close this window.
call railway up --ci
if errorlevel 1 (
  echo.
  echo UPLOAD FAILED. The old version stays online. Take a photo of this window.
) else (
  echo.
  echo DONE. The new version is online.
)
pause
