# Nokia X6-00 (RM-559)

The [Apple Silicon build](../../docs/macos.md) boots the 40.0.002 user side on the Syborg kernel with the sym94 personality. The profile targets the V21 and 312.02 regional images. Supply all four files in the [firmware manifest](firmware/40.0.002/firmware.toml), including the factory UDA for the agent tests. Its 32.0.002 filename is intentional.

## What has been tested

* The 128 MiB ARM1136 guest reached EStart, the window server, first setup, Home and Menu. The bootstrap reserves 47 MiB of guest RAM for the unpaged ROM. Do not infer handset performance or free RAM from this layout.
* The native panel is landscape. The guest supplies a 360 × 640 portrait framebuffer with single touch. Click to tap, drag to scroll and press F8 for Menu. Metal presents the framebuffer on macOS. The firmware supplies software 3D.
* The loader audit checks the composed ROM against the running ELF and exercises 32 guest device loaders. It tests short Sound streams, two synthetic camera sensors, virtual Bluetooth H4 commands, an offline WLAN scan, a detached USB controller, tracing and crash notifications. A successful factory open alone establishes no physical device support.
* The default audio path uses virtual drivers. An optional experiment binds the two original sound LDDs to the Syborg kernel using local firmware. See the [audio checks](../../docs/macos.md#original-audio-driver-experiment).

## Boundaries

The X6 profile uses the Syborg platform and keyboard in place of karap.dll and keypad_exp.dll. The modem starts without a SIM. Packet data is opt-in. No live cellular service, physical camera, Bluetooth radio or stock kernel boot is claimed. See [implementation assumptions](hacks.md) for the remaining gaps.
