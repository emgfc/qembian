/* Boot-independent X6 Syborg smoke test. No phone code or OS is executed. */
.syntax unified
.arm
.global _start
_start:
    ldr r4, =0xc0011000
    ldr r0, [r4]
    ldr r1, =0xc51d1000
    cmp r0, r1
    bne failed
    ldr r0, [r4, #12]
    cmp r0, #128
    bne failed
    ldr r0, [r4, #0x800]
    ldr r1, =0x696b6f6e  /* noki */
    cmp r0, r1
    bne failed
    ldr r0, =0x07fffffc
    ldr r1, =0x58260080
    str r1, [r0]
    ldr r2, [r0]
    cmp r1, r2
    bne failed
    ldr r4, =0x60000000
    ldr r0, [r4]
    ldr r1, =0x52425953 /* SYBR */
    cmp r0, r1
    bne failed
    ldr r0, [r4, #16]
    cmp r0, #3
    bne failed
    add r5, r4, #20
    mov r6, #3
part:
    ldr r0, [r5, #4]
    add r0, r0, r4
    add r0, r0, #4096
    ldr r0, [r0]
    ldr r1, =0x53464f52  /* ROFS */
    cmp r0, r1
    bne failed
    add r5, r5, #12
    subs r6, r6, #1
    bne part
    adr r0, good
    b print
failed:
    adr r0, bad
print:
    ldr r1, =0xc0006004
next:
    ldrb r2, [r0], #1
    cmp r2, #0
    strne r2, [r1]
    bne next
    mov r0, #0x18
    ldr r1, =0x20026
    svc #0x123456
    b .
good: .asciz "PASS Syborg ARM guest: 128 MiB, 3 ROFS partitions\n"
bad: .asciz "FAIL Syborg probe\n"
