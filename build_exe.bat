@echo off
chcp 65001 >nul
echo.
echo =========================================================
echo   Persistent Knowledge AI - EXE Build
echo =========================================================
echo.

:: Sanal ortamı aktifleştir
call .venv\Scripts\activate.bat

echo [1/3] Bağımlılıklar kontrol ediliyor...
python -m pip install pyinstaller gradio --quiet

echo.
echo [2/3] EXE oluşturuluyor (bu işlem 2-5 dakika sürebilir)...
pyinstaller persistent_ai.spec --clean --noconfirm

echo.
if exist "dist\PersistentAI\PersistentAI.exe" (
    echo [3/3] BASARILI!
    echo.
    echo EXE konumu: dist\PersistentAI\PersistentAI.exe
    echo.
    echo Tum dist\PersistentAI\ klasorunu dagitabilirsiniz.
) else (
    echo [HATA] EXE olusturulamadi. Yukaridaki hata mesajlarini kontrol edin.
)

echo.
pause
