@echo off
REM Salesforce docs mirror - full refresh (resumable; safe to stop and rerun)
REM Live progress shows in this window AND is written to dev_docs_run.log
cd /d %~dp0
echo [%date% %time%] starting dev-docs scrape (progress appears below)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "python -u scrape_sf_docs.py --all -w 8 2>&1 | Tee-Object -FilePath dev_docs_run.log -Append"
echo [%date% %time%] dev-docs done. starting help-portal refresh...
powershell -NoProfile -ExecutionPolicy Bypass -Command "python -u scrape_help_docs.py --all -w 6 2>&1 | Tee-Object -FilePath dev_docs_run.log -Append"
echo [%date% %time%] verifying...
powershell -NoProfile -ExecutionPolicy Bypass -Command "python -u verify_mirror.py --live 2>&1 | Tee-Object -FilePath dev_docs_run.log -Append"
echo [%date% %time%] ALL DONE. See dev_docs_run.log
pause
