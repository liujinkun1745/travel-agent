@echo off
setlocal
cd /d "%~dp0"
set "TASK_CACHE=%~dp0..\.cache"
set "TEMP=%TASK_CACHE%\tmp"
set "TMP=%TEMP%"
if not exist "%TEMP%" mkdir "%TEMP%"
set MAVEN_OPTS=%MAVEN_OPTS% -Djava.io.tmpdir="%TEMP%" -Dfile.encoding=UTF-8
set "MAVEN_VERSION=3.9.9"
set "TASK_MAVEN_HOME=%TASK_CACHE%\maven\apache-maven-%MAVEN_VERSION%"
if defined MAVEN_HOME if exist "%MAVEN_HOME%\bin\mvn.cmd" set "TASK_MAVEN_HOME=%MAVEN_HOME%"
if exist "%TASK_MAVEN_HOME%\bin\mvn.cmd" goto run
set "TASK_MAVEN_ZIP=%TASK_CACHE%\apache-maven-%MAVEN_VERSION%-bin.zip"
set "TASK_MAVEN_URL=https://archive.apache.org/dist/maven/maven-3/%MAVEN_VERSION%/binaries/apache-maven-%MAVEN_VERSION%-bin.zip"
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; Invoke-WebRequest -UseBasicParsing -Uri '%TASK_MAVEN_URL%' -OutFile '%TASK_MAVEN_ZIP%'; $expected=((Invoke-WebRequest -UseBasicParsing -Uri '%TASK_MAVEN_URL%.sha512').Content.Trim() -split '\s+')[0]; if($expected -notmatch '^[a-fA-F0-9]{128}$' -or (Get-FileHash -LiteralPath '%TASK_MAVEN_ZIP%' -Algorithm SHA512).Hash -ne $expected){throw 'Maven checksum mismatch'}; Expand-Archive -LiteralPath '%TASK_MAVEN_ZIP%' -DestinationPath '%TASK_CACHE%\maven' -Force"
if errorlevel 1 exit /b 1
:run
call "%TASK_MAVEN_HOME%\bin\mvn.cmd" "-Dmaven.repo.local=%TASK_CACHE%\m2" -s "%~dp0.mvn\settings.xml" %*
exit /b %errorlevel%
