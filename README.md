# Relay_STM32_CANoe

Hệ thống điều khiển **Module 8 Relay 5V** + cảm biến dòng/áp **INA219** qua **Arduino Uno** hoặc **STM32F103C8T6 (Blue Pill USB-C)**, tích hợp trực tiếp vào **Vector CANoe (CAPL)** và **Python**.

## Cấu trúc thư mục
- `arduino/relay_8ch/relay_8ch.ino` — Firmware chung cho cả Arduino Uno (`D2..D9`) và STM32F103C8T6 (`PA0..PA7`, USB-CDC, INA219 I2C `PB6/PB7`).
- `firmware/` — Bộ source C chuẩn STM32CubeIDE (HAL).
- `Libraries/Relay_Lib.cin` — Thư viện CAPL dùng chung cho CANoe (`115200 8N1`).
- `Relay_Test.can` & `Deep_sleep.can` — Script test mẫu & tích hợp Deep Sleep CANoe.
- `pc_tools/relay_cli.py` — Công cụ Python CLI điều khiển qua cổng COM.
- `docs/` — Sơ đồ đấu dây tương tác HTML & hướng dẫn chi tiết (`HANDOVER_SUMMARY.md`).

## Giao thức UART (`115200 8N1`, kết thúc `\n`)
- `PING` -> `OK PONG`
- `ON <1-8>` / `OFF <1-8>` -> `OK ON <ch>` / `OK OFF <ch>`
- `ALL ON` / `ALL OFF` -> `OK ALL ON` / `OK ALL OFF`
- `PULSE <1-8> <ms>` -> Bật `<ms>` rồi tự tắt
- `CYCLE <1-8> <ms>` -> Ngắt `<ms>` rồi tự bật lại
- `STATUS` -> `OK STATUS 00000000`
- `READ_PWR` -> `OK PWR <V> <mA>` (qua INA219)
