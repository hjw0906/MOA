$ErrorActionPreference = "Stop"
Write-Host "=== Building MOA Windows Desktop (.exe) ===" -ForegroundColor Cyan
python -m pip install --upgrade pip
pip install -r desktop/windows/requirements.txt
python -m unittest discover -s tests -p "test_*.py" -v
pyinstaller --clean --noconfirm desktop/windows/moa_windows.spec
Write-Host "Build succeeded: dist\MOA-Windows-x64.exe" -ForegroundColor Green
