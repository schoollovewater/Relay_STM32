#ifndef CMD_PARSER_H
#define CMD_PARSER_H

#include "main.h"

/**
 * @brief Khoi tao bo nhan lenh UART (bat ngat nhan 1 byte).
 * @param huart Con tro toi UART handle (VD: &huart1 hoac &huart2).
 */
void CmdParser_Init(UART_HandleTypeDef *huart);

/**
 * @brief Goi ham nay ben trong HAL_UART_RxCpltCallback() cua main.c.
 */
void CmdParser_OnRxCplt(UART_HandleTypeDef *huart);

/**
 * @brief Goi lien tuc trong vong lap while(1) cua main.c de xu ly lenh.
 */
void CmdParser_Task(void);

#endif /* CMD_PARSER_H */
