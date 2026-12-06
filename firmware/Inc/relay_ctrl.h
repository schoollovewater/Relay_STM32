#ifndef RELAY_CTRL_H
#define RELAY_CTRL_H

#include <stdint.h>
#include <stdbool.h>
#include "main.h"

/* ============================================================================
 * CAU HINH CO BAN
 * ============================================================================ */
#define RELAY_COUNT         8U

/* Module 8 Relay Songle (bo xanh co opto) la loai kich muc THAP (Active LOW):
 *   GPIO = RESET (0V)   -> Relay BAT (ON)
 *   GPIO = SET   (3.3V) -> Relay TAT (OFF)
 * Neu sau nay doi sang module kich muc CAO, chi can doi thanh 0.
 */
#define RELAY_ACTIVE_LOW    1U

/* Thoi gian toi da cho lenh PULSE / CYCLE: 10 phut (600,000 ms) */
#define RELAY_MAX_TIME_MS   600000UL

/* ============================================================================
 * BANG ANH XA CHAN GPIO (MAC DINH: PA0 -> PA7)
 * Ban co the doi chan bat ky o day ma khong can sua logic ben trong.
 * ============================================================================ */
#ifndef RELAY1_PORT
#define RELAY1_PORT GPIOA
#define RELAY1_PIN  GPIO_PIN_0
#endif

#ifndef RELAY2_PORT
#define RELAY2_PORT GPIOA
#define RELAY2_PIN  GPIO_PIN_1
#endif

#ifndef RELAY3_PORT
#define RELAY3_PORT GPIOA
#define RELAY3_PIN  GPIO_PIN_2
#endif

#ifndef RELAY4_PORT
#define RELAY4_PORT GPIOA
#define RELAY4_PIN  GPIO_PIN_3
#endif

#ifndef RELAY5_PORT
#define RELAY5_PORT GPIOA
#define RELAY5_PIN  GPIO_PIN_4
#endif

#ifndef RELAY6_PORT
#define RELAY6_PORT GPIOA
#define RELAY6_PIN  GPIO_PIN_5
#endif

#ifndef RELAY7_PORT
#define RELAY7_PORT GPIOA
#define RELAY7_PIN  GPIO_PIN_6
#endif

#ifndef RELAY8_PORT
#define RELAY8_PORT GPIOA
#define RELAY8_PIN  GPIO_PIN_7
#endif

/* ============================================================================
 * API DIEU KHIEN RELAY
 * ============================================================================ */

/**
 * @brief Khoi tao module relay, ep tat toan bo 8 kenh (an toan khi boot).
 */
void Relay_Init(void);

/**
 * @brief Bat hoac tat 1 kenh relay (ch: 1..8).
 * @return true neu hop le, false neu sai so kenh.
 */
bool Relay_Set(uint8_t ch, bool on);

/**
 * @brief Bat hoac tat dong loat ca 8 kenh.
 */
void Relay_SetAll(bool on);

/**
 * @brief Tao xung: BAT kenh trong duration_ms, sau do tu dong TAT (non-blocking).
 *        Dung gia lap dap phanh, nhan nut...
 */
bool Relay_Pulse(uint8_t ch, uint32_t duration_ms);

/**
 * @brief Ngat-bat lai nguon: TAT kenh trong off_duration_ms, sau do tu dong BAT lai.
 *        Dung test reboot nguon MHU (12V).
 */
bool Relay_Cycle(uint8_t ch, uint32_t off_duration_ms);

/**
 * @brief Doc trang thai hien tai cua 1 kenh (ch: 1..8).
 */
bool Relay_GetState(uint8_t ch);

/**
 * @brief Doc bitmask trang thai 8 kenh (bit 0 = kenh 1 .. bit 7 = kenh 8).
 */
uint8_t Relay_GetMask(void);

/**
 * @brief Ham xu ly timer dinh ky cho PULSE / CYCLE.
 *        Goi lien tuc trong vong lap while(1) cua main.c.
 */
void Relay_Task(void);

#endif /* RELAY_CTRL_H */
