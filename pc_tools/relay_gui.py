#!/usr/bin/env python3
"""
Giao dien dieu khien thu cong 8 Relay + Doc ap/dong INA219 qua STM32 (USB-CDC)
Khong can cai thu vien ngoai (dung san Python stdlib: tkinter + Win32 Serial / pyserial).

Cach chay:
  python pc_tools/relay_gui.py
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from datetime import datetime
import os
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import winreg


# ============================================================================
# 1. WIN32 SERIAL DRIVER (KHONG CAN PIP INSTALL PYSERIAL)
# ============================================================================

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
PURGE_RXCLEAR = 0x0008
PURGE_TXCLEAR = 0x0004


class DCB(ctypes.Structure):
    _fields_ = [
        ("DCBlength", wintypes.DWORD),
        ("BaudRate", wintypes.DWORD),
        ("fFlags", wintypes.DWORD),
        ("wReserved", wintypes.WORD),
        ("XonLim", wintypes.WORD),
        ("XoffLim", wintypes.WORD),
        ("ByteSize", wintypes.BYTE),
        ("Parity", wintypes.BYTE),
        ("StopBits", wintypes.BYTE),
        ("XonChar", ctypes.c_char),
        ("XoffChar", ctypes.c_char),
        ("ErrorChar", ctypes.c_char),
        ("EofChar", ctypes.c_char),
        ("EvtChar", ctypes.c_char),
        ("wReserved1", wintypes.WORD),
    ]


class COMMTIMEOUTS(ctypes.Structure):
    _fields_ = [
        ("ReadIntervalTimeout", wintypes.DWORD),
        ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
        ("ReadTotalTimeoutConstant", wintypes.DWORD),
        ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
        ("WriteTotalTimeoutConstant", wintypes.DWORD),
    ]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.GetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
kernel32.SetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
kernel32.SetCommTimeouts.argtypes = [wintypes.HANDLE, ctypes.POINTER(COMMTIMEOUTS)]
kernel32.PurgeComm.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WriteFile.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p,
]
kernel32.ReadFile.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p,
]


class Win32Serial:
    """Minimal, rock-solid Windows COM port wrapper with DTR enabled for STM32 USB-CDC."""

    def __init__(self, port: str, baudrate: int = 115200, timeout_ms: int = 800):
        self.port = port
        self.baudrate = baudrate
        self.timeout_ms = timeout_ms
        self.handle = None
        self._lock = threading.Lock()
        self.open()

    def open(self) -> None:
        dev = f"\\\\.\\{self.port}"
        h = kernel32.CreateFileW(
            dev,
            GENERIC_READ | GENERIC_WRITE,
            0,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        if h == INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            raise OSError(f"Khong mo duoc cong {self.port} (WinError {err})")

        dcb = DCB()
        dcb.DCBlength = ctypes.sizeof(DCB)
        if not kernel32.GetCommState(h, ctypes.byref(dcb)):
            kernel32.CloseHandle(h)
            raise OSError(f"GetCommState that bai tren {self.port}")

        dcb.BaudRate = self.baudrate
        dcb.ByteSize = 8
        dcb.Parity = 0   # NOPARITY
        dcb.StopBits = 0  # ONESTOPBIT
        # fBinary=1 (bit 0), fDtrControl=1 (ENABLE, bit 4), fRtsControl=1 (ENABLE, bit 12)
        dcb.fFlags = 0x0001 | (1 << 4) | (1 << 12)
        if not kernel32.SetCommState(h, ctypes.byref(dcb)):
            kernel32.CloseHandle(h)
            raise OSError(f"SetCommState that bai tren {self.port}")

        timeouts = COMMTIMEOUTS()
        timeouts.ReadIntervalTimeout = 30
        timeouts.ReadTotalTimeoutMultiplier = 0
        timeouts.ReadTotalTimeoutConstant = self.timeout_ms
        timeouts.WriteTotalTimeoutMultiplier = 0
        timeouts.WriteTotalTimeoutConstant = 1000
        kernel32.SetCommTimeouts(h, ctypes.byref(timeouts))
        kernel32.PurgeComm(h, PURGE_RXCLEAR | PURGE_TXCLEAR)
        self.handle = h

    @property
    def is_open(self) -> bool:
        return self.handle is not None

    def close(self) -> None:
        with self._lock:
            if self.handle is not None:
                try:
                    kernel32.CloseHandle(self.handle)
                except Exception:
                    pass
                self.handle = None

    def send_command(self, cmd: str) -> str:
        with self._lock:
            if self.handle is None:
                raise OSError("Chua ket noi cong COM")

            kernel32.PurgeComm(self.handle, PURGE_RXCLEAR)
            payload = (cmd.strip() + "\n").encode("ascii", errors="ignore")
            written = wintypes.DWORD(0)
            ok = kernel32.WriteFile(
                self.handle,
                payload,
                len(payload),
                ctypes.byref(written),
                None,
            )
            if not ok:
                err = ctypes.get_last_error()
                raise OSError(f"Ghi du lieu that bai (WinError {err})")

            # Doc cho den khi gap \n hoac het timeout
            buf = bytearray()
            deadline = time.monotonic() + (self.timeout_ms / 1000.0)
            chunk = ctypes.create_string_buffer(256)
            read_bytes = wintypes.DWORD(0)
            while time.monotonic() < deadline:
                ok = kernel32.ReadFile(
                    self.handle,
                    chunk,
                    256,
                    ctypes.byref(read_bytes),
                    None,
                )
                if not ok:
                    err = ctypes.get_last_error()
                    raise OSError(f"Doc du lieu that bai (WinError {err})")
                if read_bytes.value > 0:
                    buf.extend(chunk.raw[: read_bytes.value])
                    if b"\n" in buf:
                        break
                else:
                    if buf:
                        break
            return buf.decode("ascii", errors="replace").strip()


def list_com_ports() -> list[tuple[str, str]]:
    """Tra ve danh sach (COMx, label) tu Windows Registry."""
    ports: list[tuple[str, str]] = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, i)
                    ports.append((str(value), str(name)))
                    i += 1
                except OSError:
                    break
    except OSError:
        pass

    def sort_key(item: tuple[str, str]) -> tuple[int, int]:
        com, dev = item
        # Uu tien USBSER (STM32 USB-CDC) len dau
        prio = 0 if "USBSER" in dev.upper() else 1
        m = re.search(r"(\d+)", com)
        num = int(m.group(1)) if m else 999
        return (prio, num)

    ports.sort(key=sort_key)
    return ports


# ============================================================================
# 2. GIAO DIEN DIEU KHIEN MANUAL (DARK MODERN TKINTER)
# ============================================================================

BG_ROOT = "#0b1220"
BG_CARD = "#111b2e"
BG_ELEM = "#1a2742"
BORDER = "#243554"
FG_MAIN = "#e2e8f0"
FG_MUTED = "#94a3b8"
ACCENT_BLUE = "#3b82f6"
ACCENT_CYAN = "#38bdf8"
ACCENT_GREEN = "#22c55e"
ACCENT_GREEN_DK = "#14532d"
ACCENT_RED = "#ef4444"
ACCENT_RED_DK = "#7f1d1d"
ACCENT_AMBER = "#f59e0b"
ACCENT_PURPLE = "#a855f7"


class RelayControlApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("STM32 8-Relay & INA219 — Bảng Điều Khiển Manual")
        self.geometry("920x720")
        self.minsize(820, 650)
        self.configure(bg=BG_ROOT)

        self.ser: Win32Serial | None = None
        self.ch_states = [False] * 8
        self.volt_history: list[float] = []
        self.auto_poll_var = tk.BooleanVar(value=True)
        self.poll_job: str | None = None

        self._build_ui()
        self._refresh_ports()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Tu dong ket noi neu tim thay cong USB Serial (STM32)
        if self.port_combo["values"]:
            self.after(200, self._connect)

    # ------------------------------------------------------------------
    # BUILD UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Dark.TCombobox",
            fieldbackground=BG_ELEM,
            background=BG_ELEM,
            foreground=FG_MAIN,
            arrowcolor=FG_MAIN,
            bordercolor=BORDER,
        )

        # 1. HEADER & CONNECTION BAR
        top = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        top.pack(fill="x", padx=12, pady=(12, 8))

        left_hdr = tk.Frame(top, bg=BG_CARD)
        left_hdr.pack(side="left", padx=12, pady=10)
        tk.Label(
            left_hdr,
            text="STM32 8-RELAY & INA219",
            bg=BG_CARD,
            fg=ACCENT_CYAN,
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w")
        tk.Label(
            left_hdr,
            text="Điều khiển đóng/ngắt manual & giám sát điện áp / dòng điện trực tiếp",
            bg=BG_CARD,
            fg=FG_MUTED,
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        right_hdr = tk.Frame(top, bg=BG_CARD)
        right_hdr.pack(side="right", padx=12, pady=10)

        tk.Label(right_hdr, text="Cổng COM:", bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 9)).pack(
            side="left", padx=(0, 6)
        )
        self.port_var = tk.StringVar()
        self.port_combo = ttk.Combobox(
            right_hdr,
            textvariable=self.port_var,
            state="readonly",
            width=18,
            style="Dark.TCombobox",
        )
        self.port_combo.pack(side="left", padx=(0, 6))

        self._btn(right_hdr, "Làm mới", self._refresh_ports, bg=BG_ELEM).pack(side="left", padx=3)
        self.btn_connect = self._btn(right_hdr, "Kết nối", self._toggle_connect, bg=ACCENT_BLUE)
        self.btn_connect.pack(side="left", padx=3)
        self._btn(right_hdr, "PING", lambda: self._run_cmd("PING"), bg=BG_ELEM).pack(
            side="left", padx=(3, 8)
        )

        self.lbl_conn = tk.Label(
            right_hdr,
            text="● Chưa kết nối",
            bg=BG_CARD,
            fg=FG_MUTED,
            font=("Segoe UI", 9, "bold"),
        )
        self.lbl_conn.pack(side="left")

        # 2. INA219 POWER MONITOR PANEL
        pwr_frame = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        pwr_frame.pack(fill="x", padx=12, pady=(0, 8))

        pwr_left = tk.Frame(pwr_frame, bg=BG_CARD)
        pwr_left.pack(side="left", fill="y", padx=12, pady=10)

        cards = tk.Frame(pwr_left, bg=BG_CARD)
        cards.pack(fill="x")

        self.lbl_volt = self._metric_tile(cards, "ĐIỆN ÁP (INA219)", "--.-- V", ACCENT_CYAN)
        self.lbl_curr = self._metric_tile(cards, "DÒNG ĐIỆN", "---.- mA", ACCENT_AMBER)
        self.lbl_watt = self._metric_tile(cards, "CÔNG SUẤT", "---.- mW", ACCENT_PURPLE)

        pwr_ctrl = tk.Frame(pwr_left, bg=BG_CARD)
        pwr_ctrl.pack(fill="x", pady=(8, 0))
        self._btn(pwr_ctrl, "Đọc ngay (READ_PWR)", self._read_pwr, bg=ACCENT_BLUE).pack(
            side="left", padx=(0, 10)
        )
        tk.Checkbutton(
            pwr_ctrl,
            text="Tự động cập nhật (0.8s)",
            variable=self.auto_poll_var,
            bg=BG_CARD,
            fg=FG_MAIN,
            selectcolor=BG_ELEM,
            activebackground=BG_CARD,
            activeforeground=FG_MAIN,
            font=("Segoe UI", 9),
            command=self._schedule_poll,
        ).pack(side="left")

        # Live voltage sparkline canvas on the right of INA219 panel
        chart_wrap = tk.Frame(pwr_frame, bg=BG_CARD)
        chart_wrap.pack(side="right", fill="both", expand=True, padx=(4, 12), pady=10)
        tk.Label(
            chart_wrap,
            text="Biểu đồ điện áp gần nhất (V)",
            bg=BG_CARD,
            fg=FG_MUTED,
            font=("Segoe UI", 8),
        ).pack(anchor="w")
        self.canvas = tk.Canvas(
            chart_wrap,
            height=82,
            bg="#080e1a",
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        self.canvas.pack(fill="both", expand=True, pady=(3, 0))

        # 3. 8-CHANNEL MANUAL RELAY GRID
        relay_wrap = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        relay_wrap.pack(fill="x", padx=12, pady=(0, 8))

        relay_hdr = tk.Frame(relay_wrap, bg=BG_CARD)
        relay_hdr.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(
            relay_hdr,
            text="ĐIỀU KHIỂN 8 KÊNH RELAY (MANUAL)",
            bg=BG_CARD,
            fg=FG_MAIN,
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left")

        master_btns = tk.Frame(relay_hdr, bg=BG_CARD)
        master_btns.pack(side="right")
        self._btn(master_btns, "Đồng bộ STATUS", self._sync_status, bg=BG_ELEM).pack(
            side="left", padx=4
        )
        self._btn(master_btns, "BẬT HẾT (ALL ON)", self._all_on, bg="#166534").pack(
            side="left", padx=4
        )
        self._btn(master_btns, "TẮT HẾT (ALL OFF)", self._all_off, bg=ACCENT_RED).pack(
            side="left", padx=(4, 0)
        )

        grid = tk.Frame(relay_wrap, bg=BG_CARD)
        grid.pack(fill="x", padx=10, pady=(0, 12))
        for c in range(4):
            grid.columnconfigure(c, weight=1)

        self.ch_widgets = []
        for idx in range(8):
            ch = idx + 1
            r = idx // 4
            c = idx % 4
            card = tk.Frame(
                grid,
                bg=BG_ELEM,
                highlightbackground=BORDER,
                highlightthickness=1,
            )
            card.grid(row=r, column=c, padx=5, pady=5, sticky="nsew")

            row_top = tk.Frame(card, bg=BG_ELEM)
            row_top.pack(fill="x", padx=10, pady=(8, 4))
            tk.Label(
                row_top,
                text=f"KÊNH {ch} (PA{idx})",
                bg=BG_ELEM,
                fg=FG_MAIN,
                font=("Segoe UI", 9, "bold"),
            ).pack(side="left")
            lbl_st = tk.Label(
                row_top,
                text="● OFF",
                bg=BG_ELEM,
                fg=FG_MUTED,
                font=("Segoe UI", 9, "bold"),
            )
            lbl_st.pack(side="right")

            btn_toggle = tk.Button(
                card,
                text=f"BẬT KÊNH {ch}",
                bg="#1e3a5f",
                fg="#ffffff",
                activebackground=ACCENT_BLUE,
                activeforeground="#ffffff",
                relief="flat",
                cursor="hand2",
                font=("Segoe UI", 10, "bold"),
                pady=6,
                command=lambda channel=ch: self._toggle_channel(channel),
            )
            btn_toggle.pack(fill="x", padx=10, pady=(2, 6))

            sub = tk.Frame(card, bg=BG_ELEM)
            sub.pack(fill="x", padx=10, pady=(0, 8))
            tk.Button(
                sub,
                text="Pulse 0.5s",
                bg="#0f172a",
                fg=FG_MUTED,
                activebackground=BORDER,
                activeforeground=FG_MAIN,
                relief="flat",
                cursor="hand2",
                font=("Segoe UI", 8),
                command=lambda channel=ch: self._pulse_channel(channel, 500),
            ).pack(side="left", expand=True, fill="x", padx=(0, 3))
            tk.Button(
                sub,
                text="Cycle 2s",
                bg="#0f172a",
                fg=FG_MUTED,
                activebackground=BORDER,
                activeforeground=FG_MAIN,
                relief="flat",
                cursor="hand2",
                font=("Segoe UI", 8),
                command=lambda channel=ch: self._cycle_channel(channel, 2000),
            ).pack(side="right", expand=True, fill="x", padx=(3, 0))

            self.ch_widgets.append((card, lbl_st, btn_toggle))

        # 4. LIVE CONSOLE / RESULT LOG
        log_wrap = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        log_wrap.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        log_hdr = tk.Frame(log_wrap, bg=BG_CARD)
        log_hdr.pack(fill="x", padx=12, pady=(8, 4))
        tk.Label(
            log_hdr,
            text="NHẬT KÝ LỆNH & KẾT QUẢ PHẢN HỒI",
            bg=BG_CARD,
            fg=FG_MAIN,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        self._btn(log_hdr, "Xóa log", self._clear_log, bg=BG_ELEM).pack(side="right")

        txt_frame = tk.Frame(log_wrap, bg=BG_CARD)
        txt_frame.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        self.txt_log = tk.Text(
            txt_frame,
            height=8,
            bg="#080e1a",
            fg=FG_MAIN,
            insertbackground=FG_MAIN,
            relief="flat",
            font=("Consolas", 9),
            state="disabled",
            wrap="word",
        )
        sb = tk.Scrollbar(txt_frame, command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        self.txt_log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self.txt_log.tag_configure("tx", foreground=ACCENT_CYAN)
        self.txt_log.tag_configure("rx", foreground=ACCENT_GREEN)
        self.txt_log.tag_configure("err", foreground=ACCENT_RED)
        self.txt_log.tag_configure("info", foreground=FG_MUTED)

        cmd_bar = tk.Frame(log_wrap, bg=BG_CARD)
        cmd_bar.pack(fill="x", padx=12, pady=(0, 10))
        self.cmd_entry = tk.Entry(
            cmd_bar,
            bg="#080e1a",
            fg=FG_MAIN,
            insertbackground=FG_MAIN,
            relief="flat",
            highlightbackground=BORDER,
            highlightthickness=1,
            font=("Consolas", 10),
        )
        self.cmd_entry.pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 8))
        self.cmd_entry.bind("<Return>", lambda _e: self._send_manual_entry())
        self._btn(cmd_bar, "Gửi lệnh tay", self._send_manual_entry, bg=ACCENT_BLUE).pack(
            side="right"
        )

    def _btn(self, parent, text: str, command, bg: str = BG_ELEM) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg="#ffffff",
            activebackground=ACCENT_BLUE,
            activeforeground="#ffffff",
            relief="flat",
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
        )

    def _metric_tile(self, parent, title: str, init_val: str, color: str) -> tk.Label:
        box = tk.Frame(parent, bg="#080e1a", highlightbackground=BORDER, highlightthickness=1)
        box.pack(side="left", padx=(0, 8), ipadx=12, ipady=6)
        tk.Label(box, text=title, bg="#080e1a", fg=FG_MUTED, font=("Segoe UI", 8, "bold")).pack(
            anchor="w", padx=6
        )
        lbl = tk.Label(box, text=init_val, bg="#080e1a", fg=color, font=("Consolas", 18, "bold"))
        lbl.pack(anchor="w", padx=6)
        return lbl

    # ------------------------------------------------------------------
    # LOGGING
    # ------------------------------------------------------------------
    def _log(self, msg: str, tag: str = "info") -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"[{ts}] {msg}\n", tag)
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _clear_log(self) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    # ------------------------------------------------------------------
    # CONNECTION
    # ------------------------------------------------------------------
    def _refresh_ports(self) -> None:
        ports = list_com_ports()
        labels = [f"{com} ({dev.split(chr(92))[-1]})" for com, dev in ports]
        self.port_combo["values"] = labels
        if labels:
            # Giu nguyen lua chon cu neu van con, khong thi chon cong dau tien (uu tien USBSER)
            if self.port_var.get() not in labels:
                self.port_combo.current(0)
        else:
            self.port_var.set("")

    def _selected_com(self) -> str:
        val = self.port_var.get().strip()
        return val.split()[0] if val else ""

    def _toggle_connect(self) -> None:
        if self.ser and self.ser.is_open:
            self._disconnect()
        else:
            self._connect()

    def _connect(self) -> None:
        com = self._selected_com()
        if not com:
            messagebox.showwarning("Chưa có cổng COM", "Không tìm thấy cổng COM nào. Hãy cắm STM32 rồi bấm Làm mới.")
            return
        try:
            self.ser = Win32Serial(com, baudrate=115200, timeout_ms=800)
            time.sleep(0.15)
            resp = self.ser.send_command("PING")
            self.lbl_conn.configure(text=f"● Đã kết nối {com}", fg=ACCENT_GREEN)
            self.btn_connect.configure(text="Ngắt kết nối", bg=ACCENT_RED)
            self._log(f"Kết nối thành công {com} -> {resp}", "rx")
            self._sync_status()
            self._read_pwr()
            self._schedule_poll()
        except Exception as exc:
            self._disconnect(silent=True)
            self._log(f"Lỗi kết nối {com}: {exc}", "err")

    def _disconnect(self, silent: bool = False) -> None:
        if self.poll_job:
            try:
                self.after_cancel(self.poll_job)
            except Exception:
                pass
            self.poll_job = None
        if self.ser:
            self.ser.close()
            self.ser = None
        self.lbl_conn.configure(text="● Chưa kết nối", fg=FG_MUTED)
        self.btn_connect.configure(text="Kết nối", bg=ACCENT_BLUE)
        if not silent:
            self._log("Đã ngắt kết nối cổng COM.", "info")

    # ------------------------------------------------------------------
    # COMMANDS & UI UPDATES
    # ------------------------------------------------------------------
    def _run_cmd(self, cmd: str, quiet: bool = False) -> str | None:
        if not self.ser or not self.ser.is_open:
            if not quiet:
                self._log("Chưa kết nối STM32!", "err")
            return None
        try:
            if not quiet:
                self._log(f">> {cmd}", "tx")
            resp = self.ser.send_command(cmd)
            if not quiet:
                tag = "err" if resp.startswith("ERR") or not resp else "rx"
                self._log(f"<< {resp if resp else '(không phản hồi)'}", tag)
            return resp
        except Exception as exc:
            self._log(f"Mất kết nối COM khi gửi '{cmd}': {exc}", "err")
            self._disconnect(silent=True)
            return None

    def _update_channel_visual(self, idx: int, is_on: bool) -> None:
        self.ch_states[idx] = is_on
        ch = idx + 1
        card, lbl_st, btn_toggle = self.ch_widgets[idx]
        if is_on:
            card.configure(highlightbackground=ACCENT_GREEN)
            lbl_st.configure(text="● ON", fg=ACCENT_GREEN)
            btn_toggle.configure(text=f"TẮT KÊNH {ch}", bg=ACCENT_GREEN, activebackground="#16a34a")
        else:
            card.configure(highlightbackground=BORDER)
            lbl_st.configure(text="● OFF", fg=FG_MUTED)
            btn_toggle.configure(text=f"BẬT KÊNH {ch}", bg="#1e3a5f", activebackground=ACCENT_BLUE)

    def _sync_status(self) -> None:
        resp = self._run_cmd("STATUS")
        if resp and resp.startswith("OK STATUS "):
            bits = resp.split()[-1].strip()
            for i in range(min(8, len(bits))):
                self._update_channel_visual(i, bits[i] == "1")

    def _toggle_channel(self, ch: int) -> None:
        target_on = not self.ch_states[ch - 1]
        cmd = f"ON {ch}" if target_on else f"OFF {ch}"
        resp = self._run_cmd(cmd)
        if resp and resp.startswith("OK "):
            self._update_channel_visual(ch - 1, target_on)
            self.after(150, lambda: self._read_pwr(quiet=False))

    def _pulse_channel(self, ch: int, ms: int) -> None:
        resp = self._run_cmd(f"PULSE {ch} {ms}")
        if resp and resp.startswith("OK "):
            self._update_channel_visual(ch - 1, True)
            self.after(120, lambda: self._read_pwr(quiet=True))
            self.after(ms + 150, self._sync_status)
            self.after(ms + 250, lambda: self._read_pwr(quiet=True))

    def _cycle_channel(self, ch: int, ms: int) -> None:
        resp = self._run_cmd(f"CYCLE {ch} {ms}")
        if resp and resp.startswith("OK "):
            self._update_channel_visual(ch - 1, False)
            self.after(ms + 150, self._sync_status)
            self.after(ms + 250, lambda: self._read_pwr(quiet=True))

    def _all_on(self) -> None:
        if not messagebox.askyesno(
            "Xác nhận BẬT HẾT 8 kênh",
            "Lưu ý: Bật cả 8 relay cùng lúc tốn ~560mA.\n"
            "Chỉ nên dùng khi đã cấp nguồn ngoài 5V-2A cho JD-VCC.\n\nBạn vẫn muốn bật cả 8 kênh?",
        ):
            return
        resp = self._run_cmd("ALL ON")
        if resp and resp.startswith("OK "):
            for i in range(8):
                self._update_channel_visual(i, True)
            self.after(150, self._read_pwr)

    def _all_off(self) -> None:
        resp = self._run_cmd("ALL OFF")
        if resp and resp.startswith("OK "):
            for i in range(8):
                self._update_channel_visual(i, False)
            self.after(150, self._read_pwr)

    def _send_manual_entry(self) -> None:
        cmd = self.cmd_entry.get().strip()
        if not cmd:
            return
        self.cmd_entry.delete(0, "end")
        resp = self._run_cmd(cmd)
        if resp:
            if cmd.upper().startswith(("ON ", "OFF ", "ALL ", "PULSE ", "CYCLE ")):
                self.after(120, self._sync_status)
            if cmd.upper() == "READ_PWR":
                self._parse_and_display_pwr(resp)

    def _read_pwr(self, quiet: bool = False) -> None:
        resp = self._run_cmd("READ_PWR", quiet=quiet)
        if resp:
            self._parse_and_display_pwr(resp)

    def _parse_and_display_pwr(self, resp: str) -> None:
        # Format: OK PWR 5.00V 0.2mA
        m = re.search(r"OK\s+PWR\s+(-?\d+(?:\.\d+)?)V\s+(-?\d+(?:\.\d+)?)mA", resp)
        if not m:
            if "INA219_NOT_FOUND" in resp:
                self.lbl_volt.configure(text="NO INA219", fg=ACCENT_RED)
                self.lbl_curr.configure(text="-- mA")
                self.lbl_watt.configure(text="-- mW")
            return
        volt = float(m.group(1))
        curr_ma = float(m.group(2))
        power_mw = volt * curr_ma

        self.lbl_volt.configure(
            text=f"{volt:.2f} V",
            fg=ACCENT_GREEN if volt >= 3.0 else ACCENT_CYAN,
        )
        self.lbl_curr.configure(text=f"{curr_ma:.1f} mA")
        self.lbl_watt.configure(text=f"{power_mw:.1f} mW")

        self.volt_history.append(volt)
        if len(self.volt_history) > 45:
            self.volt_history.pop(0)
        self._draw_chart()

    def _draw_chart(self) -> None:
        c = self.canvas
        c.delete("all")
        w = max(c.winfo_width(), 220)
        h = max(c.winfo_height(), 70)

        if not self.volt_history:
            return

        max_v = max(6.0, max(self.volt_history) * 1.15)
        # Grid lines
        for frac in (0.25, 0.5, 0.75):
            y = h - frac * (h - 14) - 7
            c.create_line(0, y, w, y, fill="#162238", dash=(2, 3))

        c.create_text(6, 10, anchor="w", text=f"{max_v:.1f}V", fill="#475569", font=("Consolas", 8))
        c.create_text(6, h - 8, anchor="w", text="0V", fill="#475569", font=("Consolas", 8))

        n = len(self.volt_history)
        if n < 2:
            return
        pts = []
        for i, v in enumerate(self.volt_history):
            x = 34 + (i / max(1, n - 1)) * (w - 44)
            y = (h - 8) - (max(0.0, v) / max_v) * (h - 16)
            pts.extend([x, y])

        c.create_line(*pts, fill=ACCENT_CYAN, width=2, smooth=False)
        lx, ly = pts[-2], pts[-1]
        c.create_oval(lx - 3, ly - 3, lx + 3, ly + 3, fill=ACCENT_GREEN, outline="#ffffff")

    def _schedule_poll(self) -> None:
        if self.poll_job:
            try:
                self.after_cancel(self.poll_job)
            except Exception:
                pass
            self.poll_job = None
        if self.auto_poll_var.get() and self.ser and self.ser.is_open:
            self.poll_job = self.after(800, self._poll_tick)

    def _poll_tick(self) -> None:
        self.poll_job = None
        if self.auto_poll_var.get() and self.ser and self.ser.is_open:
            self._read_pwr(quiet=True)
            self._schedule_poll()

    def _on_close(self) -> None:
        self._disconnect(silent=True)
        self.destroy()


if __name__ == "__main__":
    app = RelayControlApp()
    app.mainloop()
