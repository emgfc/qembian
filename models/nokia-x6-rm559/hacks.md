# RM-559 implementation notes

| Choice | Reason | Validation still needed |
|---|---|---|
| C uses local drive 1 | The original ESTART uses NAND drive 6. Syborg exposes NVMemory at 1. E uses 2 and Z uses 9 through 11. | Guest storage probes retained data across a warm restart. Check a clean shutdown cycle. |
| [inferred] RM-356 stand-ins and modem replies | Same S60 generation and RAPIDO family. | Confirm the clients, indication payloads, 27-word display caps, panel update commands, key matrix and accelerometer protocol from guest traces. |
| [inferred] RAPIDO stream layout | Initial rates from the 5800 profile. | The MMF loop now accepts 16 kHz generated capture and renders to stereo WAV. Physical I/O remains a separate test. |
| Strict 128 MiB guest pool | Requested memory ceiling includes the emulated ROM allocation. | Measure on physical hardware before drawing conclusions. |
| [verified] ARM1136 bootstrap | The ELF reserves 47 MiB of RAM for the ROM. The page-table cluster self-map must be table zero, and the kernel vector page must include the IRQ prologue. | Recheck any different kernel or memory model. |
| [verified] ARM interworking and exception configuration | ARM-to-Thumb callbacks require BX. LeaveStart requires the SDK exception support define. | Trace exception unwinding in more applications. |
| [verified] File server module lookup | Preserve the tagged search-key bit in scodeseg.cpp under Apple Clang and use the Unicode PDD UID. All six drives then opened via normal driver discovery. | Verify persistence after reboot. |
| [inferred] F0a and F0b | The legacy slots use the sym92 locked increment and decrement shims. The X6 public calls use inline instructions. Se9 was identified in the EUSER BTraceOutBig export. | Verify a real legacy caller. |
| [inferred] Driver ABI | The compatibility layer permits the same extra trailing SendMsg slot as sym92 on DLogicalChannel. The static check passed for the six checked classes. | Verify further physical-device drivers separately. |
| [verified] Agent provisioning | The scratch-only FAT32 writer targets this UDA layout and never replaces the original drive. The stock EStart hook and serial agent run on disposable images. | Persistent sydb install and reboot remain untested. |

The macOS X6 runner enables `syborg-timer.catch-up-ticks`. The 100 kHz timer is programmed with a count of 100. It can expire more than once before the guest acknowledges an IRQ. The X6 option retains up to 63 additional 1 ms periods. Masked and one-shot interrupts keep their original semantics. Other machines default to a single pending bit. Run `python3 scripts/macos/timer_test.py` to check both behaviours with the QEMU virtual clock. A long host stall can still exceed the bound.
