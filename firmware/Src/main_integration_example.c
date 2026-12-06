/* ============================================================================
 * HUONG DAN GAN VAO FILE Core/Src/main.c DO STM32CubeIDE SINH RA
 * Ban chi can dan dung 4 vi tri USER CODE ben duoi, khong can viet them gi!
 * ============================================================================ */

/* ---------- 1. Dan vao USER CODE BEGIN Includes ---------- */
#include "relay_ctrl.h"
#include "cmd_parser.h"


/* ---------- 2. Dan vao USER CODE BEGIN 2 (sau khi MX_GPIO_Init & MX_USART1_UART_Init) ---------- */
  Relay_Init();
  CmdParser_Init(&huart1);   /* Neu dung Nucleo-64 (USART2), doi thanh &huart2 */


/* ---------- 3. Dan vao USER CODE BEGIN WHILE (ben trong while (1)) ---------- */
  while (1)
  {
    CmdParser_Task();
    Relay_Task();
  }


/* ---------- 4. Dan vao USER CODE BEGIN 4 (cuoi file main.c) ---------- */
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
    CmdParser_OnRxCplt(huart);
}
