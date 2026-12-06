"""
Thu vien & cong cu CLI dieu khien Board 8 Relay STM32 qua cong COM.
Cai dat thu vien can thiet:
    pip install pyserial

Vi du chay nhanh tu terminal:
    python relay_cli.py --port COM5 ping
    python relay_cli.py --port COM5 on 1
    python relay_cli.py --port COM5 pulse 2 500
    python relay_cli.py --port COM5 cycle 1 2000
    python relay_cli.py --port COM5 status
    python relay_cli.py --port COM5 interactive
"""

import argparse
import sys
import time

try:
    import serial
except ImportError:
    serial = None


class RelayController:
    """Class tich hop vao bat ky script Python / pytest / Robot Framework nao."""

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 1.0, boot_delay: float = 1.8):
        if serial is None:
            raise RuntimeError("Chua cai pyserial. Hay chay: pip install pyserial")
        self.ser = serial.Serial(port=port, baudrate=baudrate, timeout=timeout)
        # Arduino Uno tu reset khi mo cong COM (~1.5-1.8s); STM32 co the truyen boot_delay=0.1
        time.sleep(boot_delay)
        self.ser.reset_input_buffer()

    def close(self) -> None:
        if self.ser and self.ser.is_open:
            self.ser.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def send_cmd(self, cmd: str) -> str:
        payload = (cmd.strip() + "\n").encode("ascii")
        self.ser.write(payload)
        self.ser.flush()
        resp = self.ser.readline().decode("ascii", errors="ignore").strip()
        if not resp:
            raise TimeoutError(f"Khong nhan duoc phan hoi cho lenh: {cmd}")
        if not resp.startswith("OK"):
            raise ValueError(f"STM32 bao loi: {resp}")
        return resp

    def ping(self) -> str:
        return self.send_cmd("PING")

    def on(self, ch: int) -> str:
        return self.send_cmd(f"ON {ch}")

    def off(self, ch: int) -> str:
        return self.send_cmd(f"OFF {ch}")

    def all_on(self) -> str:
        return self.send_cmd("ALL ON")

    def all_off(self) -> str:
        return self.send_cmd("ALL OFF")

    def pulse(self, ch: int, duration_ms: int) -> str:
        return self.send_cmd(f"PULSE {ch} {duration_ms}")

    def cycle(self, ch: int, off_duration_ms: int) -> str:
        return self.send_cmd(f"CYCLE {ch} {off_duration_ms}")

    def status(self) -> str:
        return self.send_cmd("STATUS")


def main() -> int:
    parser = argparse.ArgumentParser(description="Dieu khien STM32 8-Channel Relay")
    parser.add_argument("--port", required=True, help="Cong COM (VD: COM5)")
    parser.add_argument("--baud", type=int, default=115200, help="Baudrate (mac dinh: 115200)")
    parser.add_argument("command", nargs="+", help="Lenh (VD: ping | on 1 | pulse 2 500 | interactive)")
    args = parser.parse_args()

    with RelayController(args.port, args.baud) as ctrl:
        if args.command[0].lower() == "interactive":
            print(f"Da ket noi {args.port}. Go lenh (VD: ON 1, PULSE 2 500, STATUS) hoac 'exit' de thoat.")
            while True:
                try:
                    line = input("relay> ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if not line or line.lower() in ("exit", "quit"):
                    break
                try:
                    print("<-", ctrl.send_cmd(line))
                except Exception as exc:
                    print("LOI:", exc)
        else:
            cmd_str = " ".join(args.command)
            print(ctrl.send_cmd(cmd_str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
