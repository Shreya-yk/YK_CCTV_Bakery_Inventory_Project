@echo off
REM Model testing server: http://localhost:8001
REM Uses its own database in data\poc_test. Real inventory records are never touched.
REM Click the Yatrikart logo to start a fresh audit. Photos and billing CSVs can be reused.
cd /d "%~dp0backend"
set BAKERY_TEST_MODE=1
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001
