# Tài liệu Đặc tả Hệ thống (System Specification) — Relay_STM32 & INA219

Tài liệu đặc tả phần cứng, sơ đồ chân, giao thức truyền thông UART, quy trình nạp firmware và công cụ điều khiển cho hệ thống **Điều khiển 8 Relay 5V + Giám sát nguồn INA219** bằng **STM32F103C8T6 (Blue Pill USB-C)**.

---

## 1. Kiến trúc tổng thể

```text
[PC: Manual GUI / Python CLI / Vector CANoe]
          │  USB-C (Virtual COM Port - 115200 8N1)
          ▼
   [STM32F103C8T6 Blue Pill]
     ├── PA0..PA7 (GPIO Active-LOW) ──► [Module 8 Relay 5V (Opto cách ly)]
     └── PB6/PB7  (I2C1 @ 100kHz)   ──► [Module INA219 (0x40, Rshunt 0.1Ω)]
                                              │
                     [Nguồn 12V / 5V Test] ──► COM ─► NO ─► Vin+ ─► Vin- ─► [Tải]
```

---

## 2. Đặc tả Phần cứng & Sơ đồ chân (Pinout)

### 2.1. STM32F103C8T6 ↔ Module 8 Relay 5V
- **Logic điều khiển:** Active-LOW (`LOW` = BẬT relay, `HIGH` = TẮT relay). Khi khởi động, firmware thiết lập toàn bộ `PA0..PA7 = HIGH` trước khi chuyển sang `OUTPUT` để tránh nháy tiếp điểm.
- **Tách nguồn bắt buộc:** Rút **Jumper màu vàng** nối `JD-VCC` và `VCC` trên bo Relay.

| STM32F103C8T6 | Module 8 Relay 5V | Chức năng |
| :--- | :--- | :--- |
| `PA0` .. `PA7` | `IN1` .. `IN8` | Điều khiển Kênh 1 .. Kênh 8 |
| `3.3V` | `VCC` *(hàng 10 chân)* | Nuôi LED opto cách ly |
| `GND` | `GND` | Mass chung tín hiệu |
| *(Nguồn 5V ngoài / CP2102)* | `JD-VCC` *(cụm 3 chân jumper)* | Nuôi cuộn hút 5V (~70mA/kênh) |

> **Lưu ý nguồn cuộn hút (`JD-VCC`):**
> - Không lấy `JD-VCC` trực tiếp từ chân `5V` trên bo STM32 nếu dễ gây sụt áp làm reset USB-CDC; nên cấp `5V` tách riêng (từ **CP2102 đỏ** khi test 1–2 kênh, hoặc **nguồn ngoài 5V–2A** nếu bật đồng loạt `ALL ON` cả 8 kênh).

### 2.2. STM32F103C8T6 ↔ Cảm biến dòng/áp INA219
- **Địa chỉ I2C mặc định:** `0x40` (cấu hình trong `relay_8ch.ino`: dải bus tối đa `32V`, shunt `±320mV`, `R100 = 0.1Ω` → tối đa `3.2A`, độ phân giải dòng `0.1mA`, điện áp `4mV`, lấy trung bình 16 mẫu 12-bit).

| STM32F103C8T6 | Module INA219 | Chức năng |
| :--- | :--- | :--- |
| `3.3V` | `VCC` | Nguồn logic INA219 |
| `GND` | `GND` | Mass chung (bắt buộc nối chung mass nguồn đo) |
| `PB6` | `SCL` | Xung nhịp I2C1 (100kHz) |
| `PB7` | `SDA` | Dữ liệu I2C1 |

### 2.3. Hai chế độ đấu đường nguồn đo qua Relay & INA219

1. **Chế độ Bench thực tế (12V + Tải MHU/ECU):** Xem sơ đồ tương tác tại [`docs/stm32_relay_ina219_combo.html`](stm32_relay_ina219_combo.html).
   - `+12V` → `COM` (Relay) → `NO` (Relay) → `Vin+` (INA219) → `Vin-` (INA219) → `+12V IN` (Tải) → `GND` (nối chung `GND` STM32).
2. **Chế độ Test nhanh không cần nguồn 12V & không cần tải (dùng CP2102 đỏ 5V):** Xem sơ đồ tương tác tại [`docs/stm32_cp2102_test_wiring.html`](stm32_cp2102_test_wiring.html).
   - `CP2102 [5V]` → `COM` (Relay) → `NO` (Relay) → `Vin+` (INA219).
   - **`Vin-` để trống hoàn toàn** *(tuyệt đối không nối `Vin-` xuống `GND` vì giữa `Vin+` và `Vin-` chỉ có điện trở shunt `0.1Ω`, nối xuống `GND` sẽ gây ngắn mạch 5V)*.
   - `CP2102 [GND]` → nối chung chân `G` (`GND`) bất kỳ trên STM32.

---

## 3. Đặc tả Giao thức UART (`115200 8N1`)

- **Cổng giao tiếp:** USB-CDC (Virtual COM Port trên cổng USB-C của STM32, tự động nhận trên Windows dạng `USB Serial Device (COMx)` — `VID_0483&PID_5740`).
- **Định dạng gói tin:** Chuỗi ASCII kết thúc bằng `\n` hoặc `\r\n`, không phân biệt chữ hoa/thường, độ dài tối đa `63` ký tự.
- **Non-blocking Timer:** Các lệnh `PULSE` và `CYCLE` xử lý bằng `millis()` trong `loop()`, tối đa `600000 ms` (10 phút), không làm treo nhận lệnh các kênh khác.

| Lệnh gửi (TX) | Chức năng | Phản hồi hợp lệ (RX) |
| :--- | :--- | :--- |
| `PING` | Kiểm tra kết nối STM32 | `OK PONG` |
| `ON <1-8>` | Bật kênh `<1-8>` | `OK ON <ch>` |
| `OFF <1-8>` | Tắt kênh `<1-8>` | `OK OFF <ch>` |
| `ALL ON` | Bật đồng loạt 8 kênh | `OK ALL ON` |
| `ALL OFF` | Tắt đồng loạt 8 kênh | `OK ALL OFF` |
| `PULSE <1-8> <ms>` | Bật kênh trong `<ms>` rồi tự tắt | `OK PULSE <ch> <ms>` |
| `CYCLE <1-8> <ms>` | Ngắt kênh trong `<ms>` rồi tự bật lại | `OK CYCLE <ch> <ms>` |
| `STATUS` | Đọc trạng thái 8 kênh (`1`=ON, `0`=OFF) | `OK STATUS 00000000` |
| `READ_PWR` | Đọc điện áp (V) và dòng điện (mA) qua INA219 | `OK PWR 5.00V 0.2mA` |
| `HELP` | Liệt kê toàn bộ lệnh hỗ trợ | `CMDS: PING \| ON ... \| READ_PWR` |

**Mã lỗi chuẩn:**
- `ERR UNKNOWN_CMD` — Lệnh không hợp lệ
- `ERR INVALID_CHANNEL` — Số kênh ngoài phạm vi `1..8`
- `ERR INVALID_ARG` — Tham số thời gian `<= 0` hoặc `> 600000`
- `ERR INA219_NOT_FOUND` — Không giao tiếp được với INA219 qua I2C (`0x40`)
- `ERR LINE_TOO_LONG` — Chuỗi lệnh vượt quá bộ đệm `64` byte

---

## 4. Quy trình Biên dịch & Nạp Firmware (STM32F103C8T6)

- **Source chính:** [`arduino/relay_8ch/relay_8ch.ino`](../arduino/relay_8ch/relay_8ch.ino) (chạy chung cho cả STM32 Blue Pill và Arduino Uno nhờ `#if defined(ARDUINO_ARCH_STM32)`).
- **Đấu dây nạp ST-Link V2 (SWD — đầu đối diện USB-C):**
  - Rút cáp USB-C của STM32, nối thẳng 4 dây cùng tên: `3.3V ↔ 3.3V`, `GND ↔ GND`, `SWDIO ↔ SWDIO`, `SWCLK ↔ SWCLK` *(không cắm chân 5.0V của ST-Link)*.
- **Driver Windows cần thiết:**
  - **ST-Link V2 (`VID_0483&PID_3748`):** Cài `WinUSB` bằng **Zadig** để dùng với `st-flash`.
  - **CP2102 (`VID_10C4&PID_EA60`):** Cài gói *CP210x Universal Windows Driver* (`silabser.inf` → chuột phải → *Install*).
- **Lệnh biên dịch & nạp tự động (`arduino-cli` + `st-flash`):**

```powershell
# 1. Biên dịch cho Blue Pill F103C8 với USB-CDC bật sẵn
arduino-cli compile --fqbn "STMicroelectronics:stm32:GenF1:pnum=BLUEPILL_F103C8,usb=CDCgen" --output-dir build arduino\relay_8ch

# 2. Nạp file .bin qua ST-Link V2
st-flash --reset write build\relay_8ch.ino.bin 0x08000000
```

- **Dung lượng firmware đã xác nhận:** `38,180 bytes` (~58% Flash / 64KB), `4,508 bytes` RAM (~22% / 20KB).

---

## 5. Công cụ điều khiển trên PC

| Công cụ | Đường dẫn | Mô tả |
| :--- | :--- | :--- |
| **Manual GUI (Desktop)** | [`Relay_GUI.bat`](../Relay_GUI.bat) / [`pc_tools/relay_gui.py`](../pc_tools/relay_gui.py) | Giao diện điều khiển 8 kênh manual (`ON/OFF`, `Pulse 0.5s`, `Cycle 2s`, `ALL ON/OFF`), đo áp/dòng/công suất INA219 kèm biểu đồ realtime & console log. Dùng thuần Python stdlib (`tkinter` + Win32 Serial API), **không cần `pip install`**. |
| **Python CLI** | [`pc_tools/relay_cli.py`](../pc_tools/relay_cli.py) | Điều khiển nhanh qua dòng lệnh / tích hợp script test tự động. |
| **CANoe CAPL** | [`Libraries/Relay_Lib.cin`](../Libraries/Relay_Lib.cin), [`Relay_Test.can`](../Relay_Test.can) | Tích hợp trực tiếp vào kịch bản test tự động trên Vector CANoe. |

> **Lưu ý khi dùng cổng COM:** Mỗi cổng COM trên Windows chỉ mở được bởi **1 ứng dụng duy nhất** tại một thời điểm (không mở song song GUI và CANoe/CLI trên cùng cổng `COM9`).

---

## 6. Kết quả Kiểm thử Xác nhận (Verified Bench Log)

- **Thiết bị test:** STM32F103C8T6 (`COM9`) + Module 8 Relay 5V (Kênh 2, `IN2 → PA1`) + INA219 (`PB6/PB7`) + CP2102 đỏ (`5V` test, không tải).
- **Kết quả đo thực tế:**
  - `PING` → `OK PONG`
  - `OFF 2` → `OK OFF 2` → `READ_PWR` → `OK PWR 0.88V 0.4mA` *(điện áp trôi hở mạch khi không có tải)*
  - `ON 2` → `OK ON 2` → `READ_PWR` → `OK PWR 5.00V 0.2mA` *(đóng tiếp điểm relay, đọc chuẩn 5.00V)*
  - `OFF 2` → `OK OFF 2` → `READ_PWR` → `OK PWR 0.88V 0.2mA` *(ngắt tiếp điểm ổn định, không reset USB)*
  - Giao diện `pc_tools/relay_gui.py` tự nhận `COM9 (USBSER000)`, đóng/ngắt manual và cập nhật biểu đồ điện áp ổn định.
