#include "cmd_parser.h"
#include "relay_ctrl.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define RX_RING_SIZE   128U
#define CMD_LINE_MAX   64U

static UART_HandleTypeDef *s_huart = NULL;
static uint8_t s_rx_byte = 0U;

/* Ring buffer giua ngat UART (ISR) va vong lap main (Task) */
static volatile uint8_t  s_ring[RX_RING_SIZE];
static volatile uint16_t s_ring_head = 0U;
static volatile uint16_t s_ring_tail = 0U;

/* Bo dem ghep tung dong lenh */
static char     s_line[CMD_LINE_MAX];
static uint16_t s_line_len = 0U;

static void uart_send_str(const char *str)
{
    if (s_huart == NULL || str == NULL) {
        return;
    }
    HAL_UART_Transmit(s_huart, (uint8_t *)str, (uint16_t)strlen(str), 100U);
}

static bool ring_pop(uint8_t *out)
{
    if (s_ring_head == s_ring_tail) {
        return false;
    }
    *out = s_ring[s_ring_tail];
    s_ring_tail = (uint16_t)((s_ring_tail + 1U) % RX_RING_SIZE);
    return true;
}

static void process_command(char *cmd)
{
    char resp[96];

    /* Bo khoang trang dau/cuoi */
    while (*cmd == ' ' || *cmd == '\t') {
        cmd++;
    }
    size_t len = strlen(cmd);
    while (len > 0U && (cmd[len - 1U] == ' ' || cmd[len - 1U] == '\t')) {
        cmd[--len] = '\0';
    }
    if (len == 0U) {
        return;
    }

    /* Chuyen toan bo sang CHU HOA de khong phan biet hoa/thuong */
    for (size_t i = 0; i < len; i++) {
        cmd[i] = (char)toupper((unsigned char)cmd[i]);
    }

    /* 1. PING */
    if (strcmp(cmd, "PING") == 0) {
        uart_send_str("OK PONG\r\n");
        return;
    }

    /* 2. HELP */
    if (strcmp(cmd, "HELP") == 0) {
        uart_send_str("CMDS: PING | ON <1-8> | OFF <1-8> | ALL ON | ALL OFF | PULSE <1-8> <ms> | CYCLE <1-8> <ms> | STATUS\r\n");
        return;
    }

    /* 3. STATUS */
    if (strcmp(cmd, "STATUS") == 0) {
        char bits[RELAY_COUNT + 1U];
        for (uint8_t ch = 1U; ch <= RELAY_COUNT; ch++) {
            bits[ch - 1U] = Relay_GetState(ch) ? '1' : '0';
        }
        bits[RELAY_COUNT] = '\0';
        snprintf(resp, sizeof(resp), "OK STATUS %s\r\n", bits);
        uart_send_str(resp);
        return;
    }

    /* 4. ALL ON / ALL OFF */
    if (strcmp(cmd, "ALL ON") == 0) {
        Relay_SetAll(true);
        uart_send_str("OK ALL ON\r\n");
        return;
    }
    if (strcmp(cmd, "ALL OFF") == 0) {
        Relay_SetAll(false);
        uart_send_str("OK ALL OFF\r\n");
        return;
    }

    /* 5. ON <ch> */
    unsigned int ch = 0U;
    unsigned long ms = 0UL;
    if (sscanf(cmd, "ON %u", &ch) == 1) {
        if (Relay_Set((uint8_t)ch, true)) {
            snprintf(resp, sizeof(resp), "OK ON %u\r\n", ch);
            uart_send_str(resp);
        } else {
            uart_send_str("ERR INVALID_CHANNEL\r\n");
        }
        return;
    }

    /* 6. OFF <ch> */
    if (sscanf(cmd, "OFF %u", &ch) == 1) {
        if (Relay_Set((uint8_t)ch, false)) {
            snprintf(resp, sizeof(resp), "OK OFF %u\r\n", ch);
            uart_send_str(resp);
        } else {
            uart_send_str("ERR INVALID_CHANNEL\r\n");
        }
        return;
    }

    /* 7. PULSE <ch> <ms> */
    if (sscanf(cmd, "PULSE %u %lu", &ch, &ms) == 2) {
        if (Relay_Pulse((uint8_t)ch, (uint32_t)ms)) {
            snprintf(resp, sizeof(resp), "OK PULSE %u %lu\r\n", ch, ms);
            uart_send_str(resp);
        } else {
            uart_send_str("ERR INVALID_ARG\r\n");
        }
        return;
    }

    /* 8. CYCLE <ch> <ms> */
    if (sscanf(cmd, "CYCLE %u %lu", &ch, &ms) == 2) {
        if (Relay_Cycle((uint8_t)ch, (uint32_t)ms)) {
            snprintf(resp, sizeof(resp), "OK CYCLE %u %lu\r\n", ch, ms);
            uart_send_str(resp);
        } else {
            uart_send_str("ERR INVALID_ARG\r\n");
        }
        return;
    }

    /* Lenh khong hop le */
    uart_send_str("ERR UNKNOWN_CMD\r\n");
}

void CmdParser_Init(UART_HandleTypeDef *huart)
{
    s_huart = huart;
    s_ring_head = 0U;
    s_ring_tail = 0U;
    s_line_len = 0U;

    if (s_huart != NULL) {
        HAL_UART_Receive_IT(s_huart, &s_rx_byte, 1U);
        uart_send_str("READY STM32_RELAY_8CH\r\n");
    }
}

void CmdParser_OnRxCplt(UART_HandleTypeDef *huart)
{
    if (huart == s_huart) {
        uint16_t next_head = (uint16_t)((s_ring_head + 1U) % RX_RING_SIZE);
        if (next_head != s_ring_tail) {
            s_ring[s_ring_head] = s_rx_byte;
            s_ring_head = next_head;
        }
        /* Tiep tuc cho byte tiep theo */
        HAL_UART_Receive_IT(s_huart, &s_rx_byte, 1U);
    }
}

void CmdParser_Task(void)
{
    uint8_t byte = 0U;

    while (ring_pop(&byte)) {
        if (byte == '\n' || byte == '\r') {
            if (s_line_len > 0U) {
                s_line[s_line_len] = '\0';
                process_command(s_line);
                s_line_len = 0U;
            }
        } else {
            if (s_line_len < (CMD_LINE_MAX - 1U)) {
                s_line[s_line_len++] = (char)byte;
            } else {
                /* Tran dong lenh -> reset bo dem */
                s_line_len = 0U;
                uart_send_str("ERR LINE_TOO_LONG\r\n");
            }
        }
    }
}
