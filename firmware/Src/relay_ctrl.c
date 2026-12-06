#include "relay_ctrl.h"

typedef struct {
    GPIO_TypeDef *port;
    uint16_t      pin;
} RelayPin_t;

typedef struct {
    bool     is_on;
    bool     timer_active;
    bool     target_state_after_timer;
    uint32_t start_tick;
    uint32_t duration_ms;
} RelayChannel_t;

static const RelayPin_t s_relay_pins[RELAY_COUNT] = {
    { RELAY1_PORT, RELAY1_PIN },
    { RELAY2_PORT, RELAY2_PIN },
    { RELAY3_PORT, RELAY3_PIN },
    { RELAY4_PORT, RELAY4_PIN },
    { RELAY5_PORT, RELAY5_PIN },
    { RELAY6_PORT, RELAY6_PIN },
    { RELAY7_PORT, RELAY7_PIN },
    { RELAY8_PORT, RELAY8_PIN }
};

static RelayChannel_t s_channels[RELAY_COUNT];

static void write_hardware_pin(uint8_t idx, bool on)
{
#if RELAY_ACTIVE_LOW
    GPIO_PinState pin_state = on ? GPIO_PIN_RESET : GPIO_PIN_SET;
#else
    GPIO_PinState pin_state = on ? GPIO_PIN_SET : GPIO_PIN_RESET;
#endif
    HAL_GPIO_WritePin(s_relay_pins[idx].port, s_relay_pins[idx].pin, pin_state);
    s_channels[idx].is_on = on;
}

void Relay_Init(void)
{
    for (uint8_t i = 0; i < RELAY_COUNT; i++) {
        s_channels[i].timer_active = false;
        s_channels[i].target_state_after_timer = false;
        s_channels[i].start_tick = 0U;
        s_channels[i].duration_ms = 0U;
        write_hardware_pin(i, false);
    }
}

bool Relay_Set(uint8_t ch, bool on)
{
    if (ch < 1U || ch > RELAY_COUNT) {
        return false;
    }

    uint8_t idx = ch - 1U;
    /* Lenh thu cong luon huy timer PULSE/CYCLE dang chay tren kenh do */
    s_channels[idx].timer_active = false;
    write_hardware_pin(idx, on);
    return true;
}

void Relay_SetAll(bool on)
{
    for (uint8_t i = 0; i < RELAY_COUNT; i++) {
        s_channels[i].timer_active = false;
        write_hardware_pin(i, on);
    }
}

bool Relay_Pulse(uint8_t ch, uint32_t duration_ms)
{
    if (ch < 1U || ch > RELAY_COUNT) {
        return false;
    }
    if (duration_ms == 0U || duration_ms > RELAY_MAX_TIME_MS) {
        return false;
    }

    uint8_t idx = ch - 1U;
    write_hardware_pin(idx, true); /* BAT ngay lap tuc */
    s_channels[idx].start_tick = HAL_GetTick();
    s_channels[idx].duration_ms = duration_ms;
    s_channels[idx].target_state_after_timer = false; /* Het gio thi TAT */
    s_channels[idx].timer_active = true;
    return true;
}

bool Relay_Cycle(uint8_t ch, uint32_t off_duration_ms)
{
    if (ch < 1U || ch > RELAY_COUNT) {
        return false;
    }
    if (off_duration_ms == 0U || off_duration_ms > RELAY_MAX_TIME_MS) {
        return false;
    }

    uint8_t idx = ch - 1U;
    write_hardware_pin(idx, false); /* NGAT nguon ngay lap tuc */
    s_channels[idx].start_tick = HAL_GetTick();
    s_channels[idx].duration_ms = off_duration_ms;
    s_channels[idx].target_state_after_timer = true; /* Het gio thi BAT lai */
    s_channels[idx].timer_active = true;
    return true;
}

bool Relay_GetState(uint8_t ch)
{
    if (ch < 1U || ch > RELAY_COUNT) {
        return false;
    }
    return s_channels[ch - 1U].is_on;
}

uint8_t Relay_GetMask(void)
{
    uint8_t mask = 0U;
    for (uint8_t i = 0; i < RELAY_COUNT; i++) {
        if (s_channels[i].is_on) {
            mask |= (uint8_t)(1U << i);
        }
    }
    return mask;
}

void Relay_Task(void)
{
    uint32_t now = HAL_GetTick();

    for (uint8_t i = 0; i < RELAY_COUNT; i++) {
        if (s_channels[i].timer_active) {
            /* Phep tru unsigned an toan ngay ca khi HAL_GetTick() tran 32-bit (~49 ngay) */
            if ((now - s_channels[i].start_tick) >= s_channels[i].duration_ms) {
                s_channels[i].timer_active = false;
                write_hardware_pin(i, s_channels[i].target_state_after_timer);
            }
        }
    }
}
