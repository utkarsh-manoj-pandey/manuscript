; Module 2: UART0 Driver (0xF000_0000)
; Demonstrates private labels ('loop', 'done') isolated per translation unit

.equ UART0_TX, 0xF0000000

.text
.global uart_puts
.global uart_puthex32

uart_puts:
    li      t0, UART0_TX
loop:
    lbu     t1, 0(a0)
    beqz    t1, done
    sw      t1, 0(t0)
    addi    a0, a0, 1
    j       loop
done:
    ret

uart_puthex32:
    li      t0, UART0_TX
    li      t1, 28
loop_hex:
    srl     t2, a0, t1
    andi    t2, t2, 0xF
    slti    t3, t2, 10
    bnez    t3, 1f
    addi    t2, t2, 55          ; 'A' - 10
    j       2f
1:
    addi    t2, t2, 48          ; '0'
2:
    sw      t2, 0(t0)
    addi    t1, t1, -4
    bgez    t1, loop_hex
    ret
