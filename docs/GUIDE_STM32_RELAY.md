# Hướng dẫn Dự án Điều khiển 8 Relay bằng STM32 (Tích hợp CANoe / Python)

Tài liệu này hướng dẫn từ A–Z cho người mới bắt đầu nhúng, dùng **STM32** điều khiển **Module 8 Relay 5V** để đóng/ngắt tải **12V** (nguồn MHU 12V/1A, tín hiệu phanh 12V...) và điều khiển tự động từ **CANoe (CAPL)** hoặc **Python**.

---

## 1. Cấu trúc thư mục dự án

```text
Relay_STM32/
├── docs/
│   └── GUIDE_STM32_RELAY.md          # Tài liệu hướng dẫn này
├── firmware/                         # Code nạp cho STM32 (STM32CubeIDE - HAL)
│   ├── Inc/
│   │   ├── relay_ctrl.h              # Khai báo chân & hàm điều khiển 8 relay
│   │   └── cmd_parser.h              # Khai báo bộ giải mã lệnh UART
│   └── Src/
│       ├── relay_ctrl.c              # Logic bật/tắt, PULSE, CYCLE không gây treo (non-blocking)
│       ├── cmd_parser.c              # Nhận lệnh qua ngắt UART + Ring Buffer chống mất gói
│       └── main_integration_example.c# Hướng dẫn gắn vào main.c của STM32CubeIDE
└── pc_tools/                         # Công cụ điều khiển từ máy tính
    ├── relay_capl_helper.can         # Thư viện CAPL tích hợp thẳng vào CANoe
    └── relay_cli.py                  # Thư viện & CLI Python test nhanh qua cổng COM
```

---

## 2. Danh sách linh kiện khuyên dùng

Bạn có thể chọn **1 trong 2 combo** sau (code trong thư mục `firmware/` chạy được cho **cả hai** mà không cần sửa):

### Combo A: Tiết kiệm & phổ biến nhất (~150k)
1. **STM32F103C8T6 (Blue Pill)**
2. **Mạch nạp ST-Link V2** (dùng nạp code từ máy tính vào STM32)
3. **Mạch USB-to-TTL (CP2102 hoặc FT232)** (nối STM32 với máy tính thành cổng COM ảo)
4. **Nguồn ngoài 5V - 2A** (cấp cho cuộn hút 8 relay)
5. **Dây cắm Jumper** (cái–cái và đực–cái)

### Combo B: Gọn gàng, cắm 1 cáp USB chạy luôn (~400k)
1. **STM32 Nucleo-64** (`NUCLEO-F103RB` hoặc `NUCLEO-F401RE` / `NUCLEO-F446RE`) — đã tích hợp sẵn ST-Link + cổng COM ảo trên 1 cáp USB.
2. **Nguồn ngoài 5V - 2A** + dây Jumper.

---

## 3. Sơ đồ đấu nối phần cứng

### Bước 3.1: Nối STM32 với Module 8 Relay

> **BẮT BUỘC:** Rút **Jumper màu vàng** ở góc trên bên phải module relay ra trước khi cấp điện để tách riêng nguồn logic 3.3V và nguồn cuộn hút 5V.

| Thiết bị nguồn | Chân | Nối đến Module 8 Relay | Ghi chú |
| :--- | :--- | :--- | :--- |
| **Nguồn ngoài 5V (2A)** | `+5V` | `JD-VCC` (chỗ vừa rút jumper) | Nuôi cuộn hút 8 relay |
| **Nguồn ngoài 5V (2A)** | `GND` | `GND` (chỗ jumper) | Mass cuộn hút |
| **STM32** | `3.3V` | `VCC` (hàng 10 chân) | Nuôi LED opto cách ly |
| **STM32** | `GND` | `GND` (nối chung nguồn 5V) | Mass chung tín hiệu |
| **STM32** | `PA0` | `IN1` | Điều khiển Kênh 1 |
| **STM32** | `PA1` | `IN2` | Điều khiển Kênh 2 |
| **STM32** | `PA2` | `IN3` | Điều khiển Kênh 3 |
| **STM32** | `PA3` | `IN4` | Điều khiển Kênh 4 |
| **STM32** | `PA4` | `IN5` | Điều khiển Kênh 5 |
| **STM32** | `PA5` | `IN6` | Điều khiển Kênh 6 |
| **STM32** | `PA6` | `IN7` | Điều khiển Kênh 7 |
| **STM32** | `PA7` | `IN8` | Điều khiển Kênh 8 |

### Bước 3.2: Nối STM32 với máy tính (nếu dùng Blue Pill + USB-TTL)
*(Nếu dùng bo Nucleo thì chỉ cần cắm cáp USB, không cần nối bước này, dùng `USART2`)*

| STM32F103C8T6 | Mạch USB-to-TTL (CP2102) | Ghi chú |
| :--- | :--- | :--- |
| `PA9` (USART1_TX) | `RXD` | Nối chéo TX $\leftrightarrow$ RX |
| `PA10` (USART1_RX) | `TXD` | Nối chéo RX $\leftrightarrow$ TX |
| `GND` | `GND` | Mass chung |

### Bước 3.3: Nối tải 12V (Nguồn MHU / Tín hiệu phanh)
- Cắt đôi dây **+12V** cấp vào MHU (hoặc dây tín hiệu phanh +12V):
  - Đầu từ nguồn 12V $\rightarrow$ vặn vào ốc **COM** (chân giữa của kênh tương ứng).
  - Đầu đi vào MHU / ECU $\rightarrow$ vặn vào ốc **NO** (Thường mở).
- Dây âm **GND (12V)** của nguồn 12V nối thẳng sang MHU / ECU (không đi qua relay).

---

## 4. Giao thức điều khiển qua cổng COM (UART)

- **Thông số Serial:** `115200 bps`, `8 data bits`, `No parity`, `1 stop bit` (`115200 8N1`).
- **Kết thúc lệnh:** `\n` hoặc `\r\n` (không phân biệt chữ hoa / thường).

| Lệnh gửi xuống STM32 | Chức năng | Phản hồi từ STM32 | Ví dụ ứng dụng |
| :--- | :--- | :--- | :--- |
| `PING` | Kiểm tra kết nối board | `OK PONG` | Kiểm tra bench trước khi chạy auto |
| `ON <1-8>` | Bật kênh `<1-8>` | `OK ON <ch>` | `ON 1` $\rightarrow$ Cấp nguồn MHU |
| `OFF <1-8>` | Tắt kênh `<1-8>` | `OK OFF <ch>` | `OFF 1` $\rightarrow$ Ngắt nguồn MHU |
| `ALL ON` | Bật tất cả 8 kênh | `OK ALL ON` | Test đồng loạt |
| `ALL OFF` | Tắt tất cả 8 kênh | `OK ALL OFF` | Reset trạng thái an toàn đầu/cuối test |
| `PULSE <1-8> <ms>` | Bật kênh trong `<ms>` rồi tự tắt | `OK PULSE <ch> <ms>` | `PULSE 2 500` $\rightarrow$ Giả lập đạp phanh 0.5s |
| `CYCLE <1-8> <ms>` | Ngắt kênh trong `<ms>` rồi tự bật lại | `OK CYCLE <ch> <ms>` | `CYCLE 1 2000` $\rightarrow$ Reboot nguồn MHU 2s |
| `STATUS` | Đọc trạng thái 8 kênh (1=ON, 0=OFF) | `OK STATUS 10000000` | Kiểm tra kênh 1 đang bật, 2..8 đang tắt |
| `HELP` | In danh sách lệnh | Danh sách lệnh | Tra cứu nhanh khi debug tay |

---

## 5. Hướng dẫn tạo Project trên STM32CubeIDE (5 phút)

1. Tải & cài **STM32CubeIDE** (miễn phí tại st.com).
2. Mở STM32CubeIDE $\rightarrow$ `File` $\rightarrow$ `New` $\rightarrow$ `STM32 Project`.
3. Chọn đúng chip (VD: gõ `STM32F103C8T6` nếu dùng Blue Pill) $\rightarrow$ đặt tên project $\rightarrow$ `Finish`.
4. Trong giao diện cấu hình chân (`.ioc`):
   - **SYS:** `System Core` $\rightarrow$ `SYS` $\rightarrow$ `Debug`: chọn **Serial Wire** *(cực quan trọng để nạp code được nhiều lần!)*.
   - **GPIO (8 kênh relay):** Click lần lượt vào `PA0` đến `PA7`, chọn **`GPIO_Output`**.
     - Vào `System Core` $\rightarrow$ `GPIO`, chọn `PA0..PA7` và đặt **`GPIO output level` = `High`** (vì relay kích mức thấp, đặt High để lúc mới bật điện cả 8 relay đều TẮT an toàn).
   - **UART:** `Connectivity` $\rightarrow$ `USART1` (hoặc `USART2` nếu dùng Nucleo):
     - `Mode`: **Asynchronous**
     - `Baud Rate`: **115200** Bits/s (8-N-1 mặc định).
     - Tab **NVIC Settings**: tick chọn **`USART1 global interrupt`** (Enabled).
5. Nhấn **Ctrl + S** để phần mềm tự sinh code.
6. Copy 4 file trong thư mục `firmware/Inc/` và `firmware/Src/` vào `Core/Inc/` và `Core/Src/` của project.
7. Mở `Core/Src/main.c` và dán 4 đoạn ngắn theo hướng dẫn trong file `firmware/Src/main_integration_example.c`.
8. Nhấn **Build** (hình cái búa) $\rightarrow$ **Run** (nút Play xanh) để nạp xuống mạch!
