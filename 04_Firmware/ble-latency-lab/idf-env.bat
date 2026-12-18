@echo off
REM ---------------------------------------------------------------------------
REM  Activate ESP-IDF v6.0.1 in a Command Prompt (cmd.exe) session.
REM
REM  Why this file exists: this machine's IDF was installed with the newer EIM
REM  installer, which only generates a PowerShell profile.  The bundled
REM  esp-idf\export.bat still expects the old layout
REM  (tools\python_env\idf6.0_py3.11_env) and fails here, so it cannot be used.
REM  This replicates what Microsoft.v6.0.1.PowerShell_profile.ps1 sets.
REM
REM  Usage, from any cmd prompt:
REM      D:\ble-latency-lab\idf-env.bat
REM      idf.py -C D:\bt_speaker -p COM6 flash
REM
REM  In PowerShell use the installer's own profile instead:
REM      . C:\Espressif\tools\Microsoft.v6.0.1.PowerShell_profile.ps1
REM ---------------------------------------------------------------------------

set "IDF_PATH=C:\esp\v6.0.1\esp-idf"
set "IDF_TOOLS_PATH=C:\Espressif\tools"
set "IDF_PYTHON_ENV_PATH=C:\Espressif\tools\python\v6.0.1\venv"
set "IDF_COMPONENT_LOCAL_STORAGE_URL=file://C:\Espressif\tools"
set "IDF_CCACHE_ENABLE=1"
REM idf_component_manager reads this and calls Version.coerce on it, so leaving
REM it unset makes idf.py crash before it runs any action.  Value comes from
REM esp-idf\tools\cmake\version.cmake.
set "ESP_IDF_VERSION=6.0.1"
set "ESP_ROM_ELF_DIR=C:\Espressif\tools\esp-rom-elfs\20241011/"
set "ESP_CLANG_LIBS_PATH=C:\Espressif\tools\esp-clang\esp-20.1.1_20250829\esp-clang\lib"
set "OPENOCD_SCRIPTS=C:\Espressif\tools\openocd-esp32\v0.12.0-esp32-20260304/openocd-esp32/share/openocd/scripts"

set "PATH=C:\Espressif\tools\ccache\4.12.1\ccache-4.12.1-windows-x86_64;C:\Espressif\tools\cmake\4.0.3\bin;C:\Espressif\tools\dfu-util\0.11\dfu-util-0.11-win64;C:\Espressif\tools\esp-clang\esp-20.1.1_20250829\esp-clang\bin;C:\Espressif\tools\esp-rom-elfs\20241011\;C:\Espressif\tools\esp32ulp-elf\2.38_20240113\esp32ulp-elf\bin;C:\Espressif\tools\esp32ulp-elf\2.38_20240113\esp32ulp-elf\esp32ulp-elf\bin;C:\Espressif\tools\idf-exe\1.0.3\;C:\Espressif\tools\ninja\1.12.1\;C:\Espressif\tools\openocd-esp32\v0.12.0-esp32-20260304\openocd-esp32\bin;C:\Espressif\tools\riscv32-esp-elf-gdb\16.3_20250913\riscv32-esp-elf-gdb\bin;C:\Espressif\tools\riscv32-esp-elf\esp-15.2.0_20251204\riscv32-esp-elf\bin;C:\Espressif\tools\riscv32-esp-elf\esp-15.2.0_20251204\riscv32-esp-elf\riscv32-esp-elf\bin;C:\Espressif\tools\xtensa-esp-elf-gdb\16.3_20250913\xtensa-esp-elf-gdb\bin;C:\Espressif\tools\xtensa-esp-elf\esp-15.2.0_20251204\xtensa-esp-elf\bin;C:\Espressif\tools\xtensa-esp-elf\esp-15.2.0_20251204\xtensa-esp-elf\xtensa-esp-elf\bin;C:\Espressif\tools\python\v6.0.1\venv\Scripts;%PATH%"

echo ESP-IDF v6.0.1 ready.  IDF_PATH=%IDF_PATH%
