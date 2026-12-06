/* ============================================================================
 * ARDUINO UNO - 8-CHANNEL RELAY CONTROLLER (115200 8N1)
 * Tuong thich 100% voi bo lenh STM32, CANoe CAPL (relay_capl_helper.can)
 * va Python CLI (relay_cli.py).
 *
 * So do chan mac dinh:
 *   IN1 -> D2 | IN2 -> D3 | IN3 -> D4 | IN4 -> D5
 *   IN5 -> D6 | IN6 -> D7 | IN7 -> D8 | IN8 -> D9
 *
 * Bo lenh qua cong COM (115200 bps, ket thuc bang \n hoac \r\n):
 *   PING               -> OK PONG
 *   ON <1-8>           -> OK ON <ch>
 *   OFF <1-8>          -> OK OFF <ch>
 *   ALL ON / ALL OFF   -> OK ALL ON / OK ALL OFF
 *   PULSE <1-8> <ms>   -> Bat trong <ms> roi tu tat (VD: dap phanh)
 *   CYCLE <1-8> <ms>   -> Ngat trong <ms> roi tu bat lai (VD: reboot MHU)
 *   STATUS             -> OK STATUS 10000000 (kenh 1..8)
 *   HELP               -> In danh sach lenh
 * ============================================================================
 */

#include <Arduino.h>
#include <Wire.h>
#include <ctype.h>
#include <stdio.h>
#include <string.h>

#define INA219_ADDR 0x40 // Dia chi I2C mac dinh cua INA219 (Rshunt = 0.1 Ohm)

#define RELAY_COUNT 8
#define RELAY_ACTIVE_LOW 1 // Bo 8 relay Songle xanh kich muc THAP (LOW = ON)
#define RELAY_MAX_TIME_MS 600000UL // Toi da 10 phut cho PULSE / CYCLE
#define CMD_BUF_SIZE 64

#if defined(ARDUINO_ARCH_STM32)
/* STM32F103C8T6 Blue Pill: PA0..PA7 -> IN1..IN8 (chay USB-CDC qua cong USB-C)
 */
const uint32_t RELAY_PINS[RELAY_COUNT] = {PA0, PA1, PA2, PA3,
                                          PA4, PA5, PA6, PA7};
#define BOARD_READY_BANNER "READY STM32_RELAY_8CH"
#else
/* Arduino Uno R3: D2..D9 -> IN1..IN8 */
const uint8_t RELAY_PINS[RELAY_COUNT] = {2, 3, 4, 5, 6, 7, 8, 9};
#define BOARD_READY_BANNER "READY ARDUINO_RELAY_8CH"
#endif

struct RelayChannel {
  bool is_on;
  bool timer_active;
  bool target_state_after_timer;
  unsigned long start_ms;
  unsigned long duration_ms;
};

static RelayChannel g_channels[RELAY_COUNT];
static char g_line[CMD_BUF_SIZE];
static uint8_t g_line_len = 0;

/* ============================================================================
 * DRIVER I2C NHE CHO INA219 (KHONG CAN CAI THU VIEN NGOAI)
 * ============================================================================
 */
static bool ina219WriteReg(uint8_t reg, uint16_t val) {
  Wire.beginTransmission(INA219_ADDR);
  Wire.write(reg);
  Wire.write((uint8_t)(val >> 8));
  Wire.write((uint8_t)(val & 0xFF));
  return (Wire.endTransmission() == 0);
}

static bool ina219ReadReg(uint8_t reg, uint16_t *out) {
  Wire.beginTransmission(INA219_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0)
    return false;
  if (Wire.requestFrom((uint8_t)INA219_ADDR, (uint8_t)2) != 2)
    return false;
  uint16_t hi = Wire.read();
  uint16_t lo = Wire.read();
  *out = (hi << 8) | lo;
  return true;
}

static bool ina219Read(float *bus_v, float *curr_ma) {
  /* Cau hinh 32V, +/-320mV (max 3.2A voi R100=0.1 Ohm), 12-bit 16-sample avg
   * (~8.5ms) */
  if (!ina219WriteReg(0x00, 0x3E67)) {
    return false;
  }
  delay(10);

  uint16_t raw_shunt = 0;
  uint16_t raw_bus = 0;
  if (!ina219ReadReg(0x01, &raw_shunt))
    return false;
  if (!ina219ReadReg(0x02, &raw_bus))
    return false;

  /* Shunt LSB = 10uV -> chia 0.1 Ohm => 1 LSB = 0.1 mA */
  int16_t signed_shunt = (int16_t)raw_shunt;
  *curr_ma = (float)signed_shunt * 0.1f;

  /* Bus Voltage bit [15:3], LSB = 4mV = 0.004V */
  *bus_v = (float)(raw_bus >> 3) * 0.004f;
  return true;
}

static void writeRelayHardware(uint8_t idx, bool on) {
#if RELAY_ACTIVE_LOW
  digitalWrite(RELAY_PINS[idx], on ? LOW : HIGH);
#else
  digitalWrite(RELAY_PINS[idx], on ? HIGH : LOW);
#endif
  g_channels[idx].is_on = on;
}

static void relayInitAll() {
  for (uint8_t i = 0; i < RELAY_COUNT; i++) {
    /* Ghi muc OFF truoc khi chuyen sang OUTPUT de khong bi nhay "tach" luc khoi
     * dong */
#if RELAY_ACTIVE_LOW
    digitalWrite(RELAY_PINS[i], HIGH);
#else
    digitalWrite(RELAY_PINS[i], LOW);
#endif
    pinMode(RELAY_PINS[i], OUTPUT);

    g_channels[i].is_on = false;
    g_channels[i].timer_active = false;
    g_channels[i].target_state_after_timer = false;
    g_channels[i].start_ms = 0;
    g_channels[i].duration_ms = 0;
  }
}

static bool relaySet(uint8_t ch, bool on) {
  if (ch < 1 || ch > RELAY_COUNT)
    return false;
  uint8_t idx = ch - 1;
  g_channels[idx].timer_active = false;
  writeRelayHardware(idx, on);
  return true;
}

static void relaySetAll(bool on) {
  for (uint8_t i = 0; i < RELAY_COUNT; i++) {
    g_channels[i].timer_active = false;
    writeRelayHardware(i, on);
  }
}

static bool relayPulse(uint8_t ch, unsigned long duration_ms) {
  if (ch < 1 || ch > RELAY_COUNT)
    return false;
  if (duration_ms == 0 || duration_ms > RELAY_MAX_TIME_MS)
    return false;

  uint8_t idx = ch - 1;
  writeRelayHardware(idx, true); // BAT ngay lap tuc
  g_channels[idx].start_ms = millis();
  g_channels[idx].duration_ms = duration_ms;
  g_channels[idx].target_state_after_timer = false; // Het gio thi TAT
  g_channels[idx].timer_active = true;
  return true;
}

static bool relayCycle(uint8_t ch, unsigned long off_duration_ms) {
  if (ch < 1 || ch > RELAY_COUNT)
    return false;
  if (off_duration_ms == 0 || off_duration_ms > RELAY_MAX_TIME_MS)
    return false;

  uint8_t idx = ch - 1;
  writeRelayHardware(idx, false); // NGAT nguon ngay lap tuc
  g_channels[idx].start_ms = millis();
  g_channels[idx].duration_ms = off_duration_ms;
  g_channels[idx].target_state_after_timer = true; // Het gio thi BAT lai
  g_channels[idx].timer_active = true;
  return true;
}

static void relayTask() {
  unsigned long now = millis();
  for (uint8_t i = 0; i < RELAY_COUNT; i++) {
    if (g_channels[i].timer_active) {
      if ((now - g_channels[i].start_ms) >= g_channels[i].duration_ms) {
        g_channels[i].timer_active = false;
        writeRelayHardware(i, g_channels[i].target_state_after_timer);
      }
    }
  }
}

static void processCommand(char *cmd) {
  /* Bo khoang trang dau/cuoi */
  while (*cmd == ' ' || *cmd == '\t')
    cmd++;
  size_t len = strlen(cmd);
  while (len > 0 && (cmd[len - 1] == ' ' || cmd[len - 1] == '\t')) {
    cmd[--len] = '\0';
  }
  if (len == 0)
    return;

  /* Chuyen sang CHU HOA */
  for (size_t i = 0; i < len; i++) {
    cmd[i] = (char)toupper((unsigned char)cmd[i]);
  }

  if (strcmp(cmd, "PING") == 0) {
    Serial.println(F("OK PONG"));
    return;
  }

  if (strcmp(cmd, "HELP") == 0) {
    Serial.println(
        F("CMDS: PING | ON <1-8> | OFF <1-8> | ALL ON | ALL OFF | PULSE <1-8> "
          "<ms> | CYCLE <1-8> <ms> | STATUS | READ_PWR"));
    return;
  }

  if (strcmp(cmd, "READ_PWR") == 0) {
    float v_bus = 0.0f;
    float i_ma = 0.0f;
    if (ina219Read(&v_bus, &i_ma)) {
      long v_mv = (long)(v_bus * 1000.0f + 0.5f);
      long i_u100 = (long)(i_ma * 10.0f + (i_ma >= 0 ? 0.5f : -0.5f));
      char out[48];
      snprintf(out, sizeof(out), "OK PWR %ld.%02ldV %ld.%01ldmA", v_mv / 1000L,
               (labs(v_mv) % 1000L) / 10L, i_u100 / 10L, labs(i_u100) % 10L);
      Serial.println(out);
    } else {
      Serial.println(F("ERR INA219_NOT_FOUND"));
    }
    return;
  }

  if (strcmp(cmd, "STATUS") == 0) {
    Serial.print(F("OK STATUS "));
    for (uint8_t i = 0; i < RELAY_COUNT; i++) {
      Serial.print(g_channels[i].is_on ? '1' : '0');
    }
    Serial.println();
    return;
  }

  if (strcmp(cmd, "ALL ON") == 0) {
    relaySetAll(true);
    Serial.println(F("OK ALL ON"));
    return;
  }

  if (strcmp(cmd, "ALL OFF") == 0) {
    relaySetAll(false);
    Serial.println(F("OK ALL OFF"));
    return;
  }

  unsigned int ch = 0;
  unsigned long ms = 0;

  if (sscanf(cmd, "ON %u", &ch) == 1) {
    if (relaySet((uint8_t)ch, true)) {
      Serial.print(F("OK ON "));
      Serial.println(ch);
    } else {
      Serial.println(F("ERR INVALID_CHANNEL"));
    }
    return;
  }

  if (sscanf(cmd, "OFF %u", &ch) == 1) {
    if (relaySet((uint8_t)ch, false)) {
      Serial.print(F("OK OFF "));
      Serial.println(ch);
    } else {
      Serial.println(F("ERR INVALID_CHANNEL"));
    }
    return;
  }

  if (sscanf(cmd, "PULSE %u %lu", &ch, &ms) == 2) {
    if (relayPulse((uint8_t)ch, ms)) {
      Serial.print(F("OK PULSE "));
      Serial.print(ch);
      Serial.print(' ');
      Serial.println(ms);
    } else {
      Serial.println(F("ERR INVALID_ARG"));
    }
    return;
  }

  if (sscanf(cmd, "CYCLE %u %lu", &ch, &ms) == 2) {
    if (relayCycle((uint8_t)ch, ms)) {
      Serial.print(F("OK CYCLE "));
      Serial.print(ch);
      Serial.print(' ');
      Serial.println(ms);
    } else {
      Serial.println(F("ERR INVALID_ARG"));
    }
    return;
  }

  Serial.println(F("ERR UNKNOWN_CMD"));
}

void setup() {
  relayInitAll();
  Wire.begin();
  Wire.setClock(100000);
  Serial.begin(115200);
  Serial.println(F(BOARD_READY_BANNER));
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (g_line_len > 0) {
        g_line[g_line_len] = '\0';
        processCommand(g_line);
        g_line_len = 0;
      }
    } else {
      if (g_line_len < (CMD_BUF_SIZE - 1)) {
        g_line[g_line_len++] = c;
      } else {
        g_line_len = 0;
        Serial.println(F("ERR LINE_TOO_LONG"));
      }
    }
  }

  relayTask();
}
