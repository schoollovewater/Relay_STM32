# Relay_STM32_CANoe

Hệ thống điều khiển **Module 8 Relay 5V** + cảm biến dòng/áp **INA219** qua **STM32F103C8T6 (Blue Pill USB-C)** (hoặc **Arduino Uno**), hỗ trợ **Giao diện Manual trên PC**, **Python CLI** và **Vector CANoe (CAPL)**.

## Cấu trúc thư mục
- `arduino/relay_8ch/relay_8ch.ino` — Firmware chung cho STM32F103C8T6 (`PA0..PA7`, USB-CDC, INA219 I2C `PB6/PB7`) và Arduino Uno (`D2..D9`).
- `firmware/` — Bộ source C chuẩn STM32CubeIDE (HAL).
- `pc_tools/relay_gui.py` & `Relay_GUI.bat` — **Giao diện Desktop điều khiển Manual** 8 kênh Relay + xem điện áp/dòng điện/biểu đồ INA219 realtime (không cần cài `pyserial`).
- `pc_tools/relay_cli.py` — Công cụ Python CLI điều khiển qua cổng COM.
- `Libraries/Relay_Lib.cin` & `Relay_Test.can` — Thư viện & script test mẫu CAPL cho CANoe (`115200 8N1`).
- `docs/SYSTEM_SPEC.md` — **Tài liệu đặc tả hệ thống đầy đủ** (pinout, giao thức UART, quy trình nạp ST-Link V2, kết quả test).
- `docs/stm32_relay_ina219_combo.html` — Sơ đồ đấu dây tương tác chuẩn **Bench 12V + Tải**.
- `docs/stm32_cp2102_test_wiring.html` — Sơ đồ đấu dây tương tác **Test 5V bằng CP2102 đỏ** (không cần nguồn 12V).
- `docs/GUIDE_STM32_RELAY.md` — Hướng dẫn từng bước STM32CubeIDE.

## Chạy nhanh Giao diện Manual
Double-click **`Relay_GUI.bat`** (hoặc chạy `python pc_tools/relay_gui.py`), chọn cổng **`COMx (USBSER000)`** của STM32 rồi bấm **Kết nối**.

## Giao thức UART (`115200 8N1`, kết thúc `\n`)
- `PING` -> `OK PONG`
- `ON <1-8>` / `OFF <1-8>` -> `OK ON <ch>` / `OK OFF <ch>`
- `ALL ON` / `ALL OFF` -> `OK ALL ON` / `OK ALL OFF`
- `PULSE <1-8> <ms>` -> Bật `<ms>` rồi tự tắt
- `CYCLE <1-8> <ms>` -> Ngắt `<ms>` rồi tự bật lại
- `STATUS` -> `OK STATUS 00000000`
- `READ_PWR` -> `OK PWR <V> <mA>` (qua INA219)
- `HELP` -> In danh sách lệnh
