#!/usr/bin/env python3
"""Run isolated X6 development sessions on APFS clones with QMP over stdio."""

import tempfile
import argparse, json, os, re, select, subprocess as sp, sys, time
from pathlib import Path
from boot import OUT, ROOT, device, e32, romimg
import instance


def inspect(args, work):
    instance.valid_name(args.instance)
    inst = instance.read(args.instance)
    if inst.get("primary") or instance.running(inst):
        sys.exit("Use a stopped test clone")
    os.environ["SYBORG_DEVICE"] = "nokia-x6-rm559"
    os.environ["SYBORG_INSTANCE"] = inst["_dir"]
    prof = instance.profile(inst)
    if prof["_id"] != "nokia-x6-rm559" or not 0.01 <= args.seconds <= 70:
        sys.exit("Requires X6 and 0.01 to 70 seconds")
    base = OUT.parent
    folder = base / "rom" / prof["_id"]
    if args.original_pair:
        base = base / "x6-original"
        folder = base / "audio-pair" / prof["_id"]
        from x6_original import verify_boot

        verify_boot(folder, False, True)
    out = OUT.parent / args.instance
    out.mkdir(exist_ok=True, parents=True)
    serial = out / ("debug.log" if args.gdb_test else "agent.log" if args.agent else "early.log")
    trace = out / "trace.log"
    drives = Path(inst["_dir"]) / "drives"
    for name in ("nvmemory.img", "nvmemory2.img"):
        source = drives / name
        if source.is_symlink() or not source.is_file():
            raise ValueError("expected regular test drives")
        sp.run(["/bin/cp", "-c", source, work / name], check=True)
    # A blank 16 GiB E: can take longer to format in the guest than the
    # boot timeout. Only initialise the disposable, wholly sparse copy.
    media = work / "nvmemory2.img"
    if media.stat().st_blocks == 0:
        sp.run(
            [
                "/sbin/newfs_msdos",
                "-F",
                "32",
                "-v",
                "X6DATA",
                "-b",
                "8192",
                "-S",
                "512",
                "-s",
                str(media.stat().st_size // 512),
                "-o",
                "0",
                "-u",
                "63",
                "-h",
                "255",
                media,
            ],
            check=True,
        )
        sp.run(["/sbin/fsck_msdos", "-n", media], check=True)
    if args.agent:
        from testdrive import provision

        provision(work, audit=base / "factory.exe" if args.original_pair else None)
    cmd = [
        "scripts/run-modern.sh",
        "--device",
        prof["_id"],
        "--dtb",
        device.paths(prof)["dtb"],
        "--nvmem",
        work / "nvmemory.img",
        "--nvmem2",
        work / "nvmemory2.img",
        "--serial-log",
        serial,
    ]
    if args.packet_data:
        cmd.append("--packet-data")
    if args.metal or args.cocoa:
        os.environ["SYBORG_METAL"] = "1" if args.metal else "0"
        cmd.append("--gui")
    cmd.extend(
        [
            folder / "boot.elf",
            "-nic",
            "none",
            "-snapshot",
            "-audiodev",
            "none,id=snd0",
            "-machine",
            "audiodev=snd0",
            "-S",
            "-no-reboot",
        ]
    )
    if args.original_pair:
        cmd.extend(["-global", "syborg-audio.rapido-x6=on"])
        if args.pcm or args.duplex_test:
            cmd.extend(["-d", "in_asm,exec", "-dfilter", "0x80129000+0x80000", "-D", trace])
    if args.restart_test:
        cmd.remove("-no-reboot")
    if args.packet_data:
        i = cmd.index("-nic")
        del cmd[i : i + 2]
    if args.driver_test:
        from driver_audit import inventory

        args.driver_inventory = inventory(folder)
        if "esound.ldd" in args.driver_inventory["targets"]:
            cmd[cmd.index("none,id=snd0")] = "wav,id=snd0,out.frequency=48000,path=" + str(out / "driver.wav")
    if args.speakers:
        cmd[cmd.index("none,id=snd0")] = "coreaudio,id=snd0"
    if args.pcm or args.duplex_test:
        cmd[cmd.index("none,id=snd0")] = "wav,id=snd0,out.frequency=48000,path=" + str(out / "play.wav")
    if args.gdb_test:
        from gdb_test import check

        return check(cmd + ["-gdb", "stdio"], folder)
    cmd.extend(["-qmp", "stdio"])
    if args.trace:
        cmd.extend(["-d", "in_asm", "-D", trace])
    import socket

    host, peer = socket.socketpair()
    with host, peer:
        if args.agent:
            cmd.extend(["-chardev", f"socket,id=uart1,fd={peer.fileno()}", "-serial", "chardev:uart1"])
        from mic import source

        mode = "--tone" if args.capture_test else "--microphone" if args.microphone else None
        with source(OUT.parent, mode) as mic:
            monitor(args, cmd, host, peer, folder, out, serial, trace, mic)
    if args.driver_test and "esound.ldd" in args.driver_inventory["targets"]:
        from playback_check import analyze

        channels = analyze(out / "driver.wav")
        if any(not 90 <= r.get("longest_clean_ms", 0) <= 105 for r in channels.values()):
            raise RuntimeError("Missing continuous legacy Sound tone")
        print("PASS legacy Sound 1 kHz playback in both channels")
    if args.pcm or args.duplex_test:
        from pcm_check import check

        check(out / "play.wav", args.pcm_ms)
        if args.original_pair:
            from x6_original import check_audio_run

            check_audio_run(folder, trace, out, args.pcm_ms)


def monitor(args, cmd, host, peer, folder, out, serial, trace, mic):
    fds = [peer.fileno()] if args.agent else []
    env = os.environ.copy()
    env.pop("X6_MIC_FD", None)
    if mic:
        fds.append(mic.fileno())
        env["X6_MIC_FD"] = str(mic.fileno())
    with sp.Popen(cmd, pass_fds=fds, env=env, stdin=sp.PIPE, stdout=sp.PIPE, bufsize=0) as proc:
        peer.close()
        pending = bytearray()

        def read():
            until = time.monotonic() + 4
            while b"\n" not in pending:
                if not select.select([proc.stdout], [], [], max(0, until - time.monotonic()))[0]:
                    raise TimeoutError("QMP read")
                block = os.read(proc.stdout.fileno(), 65536)
                if not block:
                    raise EOFError("QEMU exited")
                pending.extend(block)
            line, _, rest = pending.partition(b"\n")
            pending[:] = rest
            return json.loads(line)

        def execute(name, **params):
            proc.stdin.write(json.dumps({"execute": name, "arguments": params}).encode() + b"\n")
            while True:
                res = read()
                if "error" in res:
                    raise RuntimeError(res)
                if "return" in res:
                    return res["return"]

        try:
            print("QMP", read()["QMP"]["version"]["qemu"])
            execute("qmp_capabilities")
            print("Initial status", execute("query-status")["status"])
            execute("cont")
            if args.demo:
                from console import demo

                demo(execute, out)
            start = time.monotonic()
            for second in sorted(set(args.screen)):
                if not 0 < second <= args.seconds:
                    raise ValueError("capture time must be inside test")
                time.sleep(max(0, start + second - time.monotonic()))
                filename = out / f"frame-{second}.ppm"
                execute("screendump", filename=str(filename))
                print("Captured", filename.name, flush=True)
            time.sleep(max(0, start + args.seconds - time.monotonic()))
            session = None
            if args.agent:
                from guest import Session

                session = Session(host)
            if args.restart_test:
                session.restart(serial, args.restart_idle)
            if args.driver_test:
                from driver_audit import exercise

                exercise(session, serial, folder, out, args.driver_inventory)
            if args.original_pair and (args.pcm or args.duplex_test):
                from x6_original import probe_factories

                probe_factories(session, serial, out, args.original_pair)
            if args.hardware_test:
                from physical_audio import exercise

                exercise(session, serial, args.speakers, args.microphone)
            if args.sensor_test:
                session.sensor(serial, execute)
            if args.network_test:
                from packet import connect

                connect(session, serial)
            if args.original_pair and (args.pcm or args.duplex_test):
                # Exclude extension initialization and RDevice factory probes.
                def mark():
                    execute("stop")
                    offset = trace.stat().st_size
                    execute("cont")
                    return offset

                start_idle = mark()
                time.sleep(2)
                start_pcm = mark()
            if args.capture_test:
                action = "duplex" if args.duplex_test else "record"
                code = session.launch(r"C:\sys\bin\pcmtest.exe", action + " 500 16000", timeout=35)
                if code:
                    raise RuntimeError(f"Guest capture failed {code}")
                time.sleep(2)
                from pcm_check import capture

                capture(serial)
            if args.pcm:
                code = session.launch(r"C:\sys\bin\pcmtest.exe", f"play {args.pcm_ms} 16000 1", timeout=40)
                if code:
                    raise RuntimeError(f"Guest playback failed {code}")
                time.sleep(2)
            if args.original_pair and (args.pcm or args.duplex_test):
                end_pcm = mark()
                offsets = [start_idle, start_pcm, end_pcm]
                (out / "pcm-offsets.json").write_text(json.dumps(offsets))
            if args.console:
                from console import run

                run(execute, out, session)
            execute("stop")
            if execute("query-status")["running"]:
                raise RuntimeError("QEMU failed to stop")
            regs = execute("human-monitor-command", **{"command-line": "info registers"})
            (out / "regs.log").write_text(regs)
            print("\n".join(regs.splitlines()[:7]))
            for command in args.monitor:
                if not re.fullmatch(r"xp?/[1-9][0-9]?[ix]w? 0x[0-9a-fA-F]{1,8}", command):
                    raise ValueError("expected a bounded memory read")
                print(execute("human-monitor-command", **{"command-line": command}))
            execute("quit")
            if proc.wait(timeout=3):
                raise RuntimeError("QEMU error")
        finally:
            if proc.poll() is None:
                proc.kill()
    data = serial.read_bytes()
    print("UART bytes", len(data))
    if not data.startswith(b"BM"):
        sys.exit("ARM startup did not report the MMU transition")
    if b"FAULT:" in data or b"Critical thread " in data:
        sys.exit("Guest fault during startup. See " + str(serial))
    if args.seconds >= 60:
        for marker in (b"ESTART exit", b"EwSrv.exe::Wserv", b"SYBROFS: flash"):
            if marker not in data:
                sys.exit("Missing boot marker " + repr(marker))
        print("PASS EStart, window server and ROFS, no kernel fault")
    if args.trace:
        r = romimg.Rom((folder / "candidate.img").read_bytes())
        k = r.image(r.u32(r.primary + 4))
        elf = e32.Elf(OUT / "ekern.elf")
        visited = set()
        with trace.open("rb") as source:
            for line in source:
                if line.startswith(b"0x"):
                    visited.add(int(line[2:10], 16))
        hits = [
            sym
            for sym, v in elf.symbols.items()
            if v - e32.CODE + k["code"] in visited and not sym.startswith("$")
        ]
        (out / "visited.log").write_text("\n".join(hits))
        print("Executed kernel symbols", len(hits), "KernelMain" in hits)
        if k["entry"] not in visited or "KernelMain" not in hits:
            sys.exit("No verified KernelMain entry")


if __name__ == "__main__":
    os.chdir(ROOT)
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--seconds", type=float, default=25)
    parser.add_argument("--screen", action="append", type=int, default=[])
    parser.add_argument("--monitor", action="append", default=[])
    display = parser.add_mutually_exclusive_group()
    display.add_argument("--metal", action="store_true")
    display.add_argument("--cocoa", action="store_true")
    modes = parser.add_mutually_exclusive_group()
    for mode in (
        "pcm",
        "capture-test",
        "duplex-test",
        "driver-test",
        "sensor-test",
        "restart-test",
        "hardware-test",
        "network-test",
        "gdb-test",
    ):
        modes.add_argument("--" + mode, action="store_true")
    for flag in ("agent", "console", "demo", "trace", "original-pair", "speakers", "microphone"):
        parser.add_argument("--" + flag, action="store_true")
    parser.add_argument("--pcm-ms", type=int, default=500)
    parser.add_argument("--restart-idle", type=int, default=0)
    args = parser.parse_args()
    args.packet_data = args.network_test
    if args.duplex_test:
        args.capture_test = True
    if args.pcm_ms != 500 and not (args.pcm and 500 <= args.pcm_ms <= 10000):
        parser.error("Use --pcm with a duration of 500 to 10000 ms")
    if not 0 <= args.restart_idle <= 600 or (args.restart_idle and not args.restart_test):
        parser.error("Use --restart-test and up to 600 seconds of idle time")
    if args.microphone and not args.hardware_test:
        parser.error("Microphone input requires --hardware-test")
    if args.speakers and not (args.hardware_test or args.console):
        parser.error("Speaker output requires --hardware-test or --console")
    if args.hardware_test and not (args.microphone or args.speakers):
        parser.error("Choose --speakers and/or --microphone for the hardware test")
    if args.original_pair and (
        args.driver_test
        or args.trace
        or args.network_test
        or args.hardware_test
        or args.gdb_test
        or args.sensor_test
        or args.restart_test
    ):
        parser.error("Use the original sound pair for offline playback, duplex tests or the desktop")
    automatic = any(
        (
            args.pcm,
            args.capture_test,
            args.hardware_test,
            args.network_test,
            args.driver_test,
            args.sensor_test,
            args.restart_test,
        )
    )
    if (automatic or args.gdb_test) and (args.console or args.demo):
        parser.error("Run automatic checks separately from interactive mode")
    if args.gdb_test and (args.trace or args.agent):
        parser.error("Run the debugger probe separately")
    if automatic or args.agent:
        args.agent = True
        args.seconds = max(25, args.seconds)
    with tempfile.TemporaryDirectory(dir=OUT.parent) as scratch:
        inspect(args, Path(scratch))
