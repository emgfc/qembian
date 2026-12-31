# Nokia X6 on Apple Silicon

This experimental Darwin build runs the Nokia RM-559 user side on the open EKA2 kernel under QEMU TCG. It targets the [X6 firmware profile](../models/nokia-x6-rm559/README.md) and keeps the macOS build under `build/mac` and `build/qemu-modern/darwin`. Use a dedicated checkout because QEMU sources, the install link and the EPOC source tree are shared with other build methods.

## Build the host

Use a case-insensitive APFS volume, Xcode command line tools, Homebrew Python 3.11 or newer, CMake, gettext, libffi, PCRE2 and Perl. The ARM linker can be LLVM ld.lld on PATH or rust-lld from an installed Rust toolchain. The scripts use Bash.

```sh
bash scripts/macos/fetch.sh
bash scripts/macos/bootstrap.sh
python3 tests/syborg_audio_test.py
python3 scripts/macos/timer_test.py
python3 scripts/macos/transport_test.py
```

The fetcher downloads source archives identified by `sources.lock` and `scripts/macos/sources.sha256`. It checks existing archives too. Bootstrap uses the local files. If the host Python lacks the bundled setuptools wheel, install setuptools, packaging and wheel in `build/mac/env` and rerun bootstrap.

The optional P1i and N95 storage tests use GNU mtools to format and inspect temporary FAT images. They run without firmware.

```sh
brew install mtools
python3 tests/device_py_test.py -v DeviceTest.test_p1i_memory_stick_starts_formatted DriveFiles
```

Cocoa uses CoreGraphics by default. The optional Metal path blits a BGRA framebuffer to a CAMetalLayer and falls back for unsupported surfaces. It does not accelerate guest GLES. This target omits the host GL device, FFmpeg decoding and the recorder UI. To test padded rows in both orientations without firmware, run

```sh
clang -framework Foundation -framework Metal -framework QuartzCore \
  scripts/macos/metal_test.m -o build/mac/metal-test
build/mac/metal-test
```

Exit 77 means no Metal device was visible. A monitor screenshot alone cannot verify a Metal submission.

## Build the guest

Supply a Symbian^1 SDK with GCCE headers, the ARMv5 import libraries and usrt2_2.lib. Set these two paths for your installation. Keep the SDK and Nokia files outside the source tree. The import command needs your own RM-559 package, including its UDA for the disposable debug agent. No SDK executables run on the Mac.

```sh
export SYMBIAN_INCLUDE="/path/to/epoc32/include"
export SYMBIAN_LIBGCC="/path/to/arm-none-symbianelf/4.4.1/libgcc.a"
python3 tools/fw/store.py import /path/to/RM-559
python3 tools/fw/inventory.py --device nokia-x6-rm559
python3 tools/device.py identify x6
python3 tools/device.py check x6

python3 scripts/macos/ekern.py x6
python3 scripts/macos/drivers.py x6
python3 tests/device_py_test.py DeviceTest.test_built_keymap_is_current
python3 scripts/macos/compose.py x6
python3 scripts/macos/boot.py
python3 scripts/macos/agent.py
SYBORG_ABI_ROM="$PWD/build/mac/rom/nokia-x6-rm559/candidate.img" \
  python3 tools/personality/check.py --device x6
```

Apple Clang builds ARM objects. The E32 converter uses ELF symbols and SDK import ordinals. The composer checks the resulting directory entries and extension chain. The ARM bootstrap supplies the page tables, exception vectors and initial stacks. The ABI check compares driver slots and EUSER executive calls. See [the model notes](../models/nokia-x6-rm559/hacks.md) for compatibility assumptions.

## Launch a disposable phone

Run the following once for fresh instances. Stop the primary before cloning it.

```sh
python3 tools/instance.py create x6 nokia-x6-rm559 --gl soft --audio host
python3 scripts/macos/x6.py prepare --instance x6
python3 tools/instance.py clone x6 x6-test
python3 scripts/macos/x6.py probe --instance x6-test
scripts/macos/Watch-X6.command
```

The ARM probe checks RAM and all three ROFS mappings. Only the locally assembled probe enables semihosting. The launcher opens an offline, silent snapshot with Metal requested. Wait for first setup. Type `quit` in Terminal to close it. For CoreGraphics, use `python3 scripts/macos/smoke.py --instance x6-test --cocoa --console --seconds 1`. The X6 uses absolute touch input, so the launcher keeps the Mac pointer visible unless QEMU_DISPLAY specifies show-cursor explicitly.

The smoke runner rejects primary and running instances. It clones both drives and formats only a wholly sparse temporary E drive. It uses a QMP pipe and optionally a socket pair for the serial debug agent. No Qt or third-party package is needed. Use only test data. Screenshots, traces, guest logs and test WAVs stay under `build/mac/<instance>`. They can contain guest data and should remain private.

## Verify the guest

```sh
bash scripts/macos/verify.sh x6-test
```

This checks the boot, kernel entry, physical memory layout, virtual peripherals and synthetic audio. The firmware must match the model. Run one session at a time per clone. To test other paths separately, select a command below.

```sh
python3 scripts/macos/smoke.py --instance x6-test --agent --console
python3 scripts/macos/smoke.py --instance x6-test --restart-test --restart-idle 120
python3 scripts/macos/smoke.py --instance x6-test --pcm --pcm-ms 5010
python3 scripts/macos/smoke.py --instance x6-test --duplex-test
```

The duplex test supplies a generated 900 Hz input and measures a 1 kHz output in QEMU. The finite 16 kHz probe feeds a 100 ms silent buffer after the requested samples to drain MMF. The measured signal excludes this silence. This check cannot establish real-time application latency.

Hardware tests are separate. Add `--hardware-test --speakers` to the smoke command for a half-second tone on the default output. Use `--hardware-test --microphone` only for an intentional microphone check. The helper asks macOS for permission, transmits samples over an inherited socket and reports levels for the two-second guest recording. The test saves no microphone audio file. The separate `--network-test` enables user networking and a simulated SIM and pings the virtual gateway. It does not check carrier service.

## Original audio driver experiment

The default guest uses the X6 stand-ins. This optional offline experiment needs the same local core, candidate and ROFS layout as the tested build. It refuses mismatched hashes. Other SDK or compiler versions may produce a different layout. Leave the guards in place.

```sh
python3 scripts/macos/agent.py --original-factory
python3 scripts/macos/x6_original.py --audio-pair
python3 scripts/macos/smoke.py --instance x6-test --original-pair --pcm --pcm-ms 5010
```

The builder writes a separate image under `build/mac/x6-original/audio-pair`. Move any existing experiment aside before rebuilding. It keeps the original AAMdaifDriver.ldd and esound.ldd executable bytes at their XIP addresses and redirects kernel imports by ordinal. It verifies both code regions in the boot ELF. The kernel remains Syborg. QEMU models the DSP rings and modem replies. The test checks both factories, compares trace activity during idle and playback, and measures both WAV channels. The MMF tone exercises AAMdaifDriver. A successful esound factory check does not prove playback through that driver.

The supported target here is the hybrid X6. A complete stock silicon boot, general-purpose host GL and the full graphical debugger workflow remain outside this build.
