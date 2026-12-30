/* ARM1136 Syborg reset for a preloaded X6 snapshot. See boot.py for layout. */
.syntax unified
.arm
.global _start
_start:
    msr cpsr_c, #0xd3
    ldr r4, =0xc0006004
    mov r5, #'B'
    str r5, [r4]
    mov r0, #0
    mcr p15,0,r0,c8,c7,0
    mov r2, #2
    mcr p15,0,r2,c2,c0,2
    ldr r1, =PD_PHYS
    mcr p15,0,r1,c2,c0,0
    mcr p15,0,r1,c2,c0,1
    mov r1, #1
    mcr p15,0,r1,c3,c0,0
    mrc p15,0,r2,c1,c0,0
    orr r2,r2,#0xc00000
    orr r2,r2,#0x2000
    bic r2,r2,#2
    orr r2,r2,#1
    ldr r3, =mapped+0x80000000
    mcr p15,0,r2,c1,c0,0
    mcr p15,0,r0,c7,c5,4
    bx r3
mapped:
    ldr r4, =0xc1000000
    str r0, [r4]
    mcr p15,0,r0,c7,c10,4
    mcr p15,0,r0,c8,c7,0
    msr cpsr_c, #0xd2
    ldr sp, =0xc003a000
    msr cpsr_c, #0xd1
    ldr sp, =0xc003c000
    msr cpsr_c, #0xdb
    ldr sp, =0xc003e000
    msr cpsr_c, #0xd7
    ldr sp, =0xc0040000
    msr cpsr_c, #0xd3
    ldr sp, =STACK
    ldr r4, =0xc6006004
    mov r5, #'M'
    str r5, [r4]
    mov r0, #0x80000000
    mov r1, #0xc0000000
    mrc p15,0,r2,c0,c0,0
    str r2, [r1,#64]
    ldr lr, =ENTRY
    bx lr
