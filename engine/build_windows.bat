@echo off
rem Compiles the engine on Windows. Needs: g++ (MSYS2) and the Microsoft MPI SDK (msmpisdk.msi).
cd /d "%~dp0"
where g++ >nul 2>nul || (echo g++ was not found. Install MSYS2 and add C:\msys64\ucrt64\bin to PATH. & exit /b 1)
set FLAGS=-O2 -std=c++17 -static
g++ %FLAGS% serial_engine.cpp -o serial_engine.exe || exit /b 1
g++ %FLAGS% test_engine.cpp -o test_engine.exe || exit /b 1
if defined MSMPI_INC goto sdk
rem Without the SDK, use the MSYS2 package named msmpi
g++ %FLAGS% timetable_engine.cpp -lmsmpi -o timetable_engine.exe || exit /b 1
goto done
:sdk
g++ %FLAGS% -include cstdint -I"%MSMPI_INC%." timetable_engine.cpp "%MSMPI_LIB64%msmpi.lib" -o timetable_engine.exe || exit /b 1
:done
echo Done: timetable_engine.exe, serial_engine.exe, test_engine.exe
