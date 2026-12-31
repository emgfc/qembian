"""Compare the firmware inventory, built image and actual Symbian factory loaders."""

from pathlib import Path
import hashlib
import json
import re
import time
import struct
from compose import romcompose, device, order


def stock_imports(core, flat, original):
    """Count statically bound ARM import veneers to one stock DLL.

    The core dependency list omits many ROM imports. Only count aligned
    LDR pc, [pc, #-4] with the next word pointing at a provider export.
    Other branch encodings, data imports and runtime loads are unmeasured.
    """
    base = core["base"]
    provider = original["image"]
    offset = provider["expdir"] - base
    count = provider["expcount"]
    if offset < 0 or offset + count * 4 > len(flat):
        raise ValueError("Invalid platform export directory")
    targets = set(struct.unpack_from("<%dI" % count, flat, offset))
    targets = {
        addr for addr in targets if provider["code"] <= (addr & ~1) < provider["code"] + provider["codesize"]
    }
    pattern = struct.pack("<I", 0xE51FF004)
    imports = {}
    used = set()
    for other in core["files"]:
        image = other.get("image")
        if not image or other["addr"] == original["addr"]:
            continue
        start = image["code"] - base
        end = start + image["codesize"]
        if start < 0 or end > len(flat):
            continue
        pos = flat.find(pattern, start, end)
        hits = set()
        while pos != -1 and pos + 8 <= end:
            if pos % 4 == 0:
                target = struct.unpack_from("<I", flat, pos + 4)[0]
                if target in targets:
                    hits.add(target)
            pos = flat.find(pattern, pos + 1, end)
        if hits:
            imports[Path(other["path"]).name.lower()] = len(hits)
            used.update(hits)
    return dict(stock_arm_importers=dict(sorted(imports.items())), distinct_referenced_code_targets=len(used))


def inventory(folder):
    profile = device.load(folder.name)
    core = json.loads(Path(device.paths(profile)["core_json"]).read_text())
    firmware = {
        Path(f["path"]).name.lower() for f in core["files"] if f["path"].lower().endswith((".ldd", ".pdd"))
    }
    data, rom, files = romcompose.load(folder / "candidate.img")
    images = {Path(f["path"]).name.lower(): f for f in files if f["path"].lower().startswith("sys/bin/")}
    # The ELF embeds the candidate after a 4 KiB ELF header. Compare each
    # selected module to avoid attributing results to a stale boot image.
    targets = []
    with (folder / "boot.elf").open("rb") as elf:
        for kind, key, alias in order(profile):
            if kind != "device":
                continue
            matches = [n for n in (alias.lower() + ".ldd", alias.lower() + ".pdd") if n in images]
            if len(matches) != 1 or not re.fullmatch(r"[a-z0-9_]{1,60}\.[lp]dd", matches[0]):
                raise ValueError("Missing or ambiguous ROM device " + alias)
            name = matches[0]
            f = images[name]
            h = f["image"]
            if not f["att"] & 128 or not h["flags"] & 0x10000000 or not h["expcount"]:
                raise ValueError("Not a loadable ROM device " + name)
            pos = f["addr"] - rom.base
            size = 120 + h["codesize"] + h["datasize"]
            elf.seek(4096 + pos)
            if elf.read(size) != data[pos : pos + size]:
                raise ValueError("Stale ELF for " + name)
            targets.append(name)
    # The .ldd/.pdd inventory excludes both stock platform DLLs. Check
    # these separately and verify the two replacement images in the ELF.
    platforms = {}
    flat = Path(device.paths(profile)["core_flat"]).read_bytes()
    for name, replacement in [("karap.dll", "kasyborg.dll"), ("keypad_exp.dll", "ekeyb.dll")]:
        original = next(f for f in core["files"] if Path(f["path"]).name.lower() == name)
        image = images[replacement]
        pos = image["addr"] - rom.base
        size = 120 + image["image"]["codesize"] + image["image"]["datasize"]
        with (folder / "boot.elf").open("rb") as elf:
            elf.seek(4096 + pos)
            if elf.read(size) != data[pos : pos + size]:
                raise ValueError("Stale ELF for " + replacement)
        platforms[name] = dict(
            stock_export_slots=original["image"]["expcount"],
            direct_core_dependents=sorted(
                f["path"] for f in core["files"] if original["addr"] in f.get("image", {}).get("deps", [])
            ),
            original_name_present=name in images,
            syborg_provider=replacement,
            **stock_imports(core, flat, original),
        )
    missing_platforms = set(platforms) - set(images)
    declared = set(device.get(profile, "kernel.missing_drivers", []))
    absent = firmware - set(images)
    return dict(
        platforms=platforms,
        missing_platforms=sorted(missing_platforms),
        boot_sha256=hashlib.sha256((folder / "boot.elf").read_bytes()).hexdigest(),
        targets=sorted(targets, key=lambda n: (n.endswith(".ldd"), n)),
        firmware_device_count=len(firmware),
        absent=sorted(absent),
        declared_missing=sorted(declared),
        unlisted_absent=sorted((absent | missing_platforms) - declared),
        inherited=sorted(n for n in firmware & set(images) if not images[n]["att"] & 128),
        extensions=sorted(n for n in firmware & set(images) if images[n]["att"] & 128 and n not in targets),
    )


def input_check(serial, execute):
    start = serial.stat().st_size
    keys = ["f8", "f5", "f6", "f15", "f13"]
    for key in keys:
        execute("send-key", keys=[{"type": "qcode", "data": key}], **{"hold-time": 100})
        time.sleep(0.3)
    if b"X6KEYS: five pairs accepted" not in serial.read_bytes()[start:]:
        raise RuntimeError("No guest EKeyb confirmation. Build with X6_KEY_PROBE=1.")
    start = serial.stat().st_size
    # A tap in the upper margin avoids accepting any first-boot dialog.
    for down in [True, False]:
        events = [{"type": "abs", "data": {"axis": a, "value": v}} for a, v in [("x", 16000), ("y", 600)]]
        events.append({"type": "btn", "data": {"button": "left", "down": down}})
        execute("input-send-event", events=events)
        time.sleep(0.25)
    if not re.search(rb"exyin press \d+ events \d+ ms, 0 overflows", serial.read_bytes()[start:]):
        raise RuntimeError("Touch press and release missing")
    print("PASS guest key down/up pairs and touch press without overflow")
    return keys


def exercise(session, serial, folder, out, report, execute=None):
    targets = report["targets"]
    if not targets or len(targets) != len(set(targets)):
        raise ValueError("Empty or duplicate driver test targets")

    def run(args):
        start = serial.stat().st_size
        rc = session.launch(r"C:\sys\bin\x6audit.exe", args, timeout=20)
        if rc:
            raise RuntimeError(f"Guest loader probe exited {rc}")
        time.sleep(0.15)
        return serial.read_bytes()[start:].decode("ascii", "replace")

    def factories():
        names = re.findall(r"X6AUDIT: factory ([01]) ([^\r\n]+)", run("list"))
        if not all(any(k == kind for k, n in names) for kind in ("0", "1")):
            raise RuntimeError("Missing factory enumeration")
        return sorted(("PDD " if k == "1" else "LDD ") + n for k, n in names)

    _, report["memory_before"] = session.link.request("mem", [])
    report["before"] = factories()
    for driver, factory in (("mednand.pdd", "Media.Nand"), ("medmmc.pdd", "Media.MmcF")):
        if driver in report["extensions"] and "PDD " + factory not in report["before"]:
            raise RuntimeError("Missing storage factory " + factory)
    results = {}
    todo = targets.copy()
    while todo:
        group = [todo.pop(0)]
        while todo and len(" ".join(group + [todo[0]])) <= 160:
            group.append(todo.pop(0))
        log = run(" ".join(group))
        rows = re.findall(r"X6AUDIT: load (\S+) (-?\d+)", log)
        if [n for n, r in rows] != group:
            raise RuntimeError("Incomplete loader results for " + str(group))
        results.update((n, int(r)) for n, r in rows)
    if "camldd.ldd" in targets:
        frames = run("camcheck")
        if all(f"synthetic sensor {unit} frames 3 cancel overflow restart ok" in frames for unit in [0, 1]):
            report["test_pattern"] = "3 frames per sensor, RGB565, 160x120, cancel, overflow and restart"
        elif not execute and all(f"synthetic sensor {unit} frames 2 cancel ok" in frames for unit in [0, 1]):
            report["test_pattern"] = "2 frames per sensor, RGB565, 160x120, cancel"
        else:
            raise RuntimeError("Missing virtual camera confirmation")
        print("PASS synthetic cameras:", report["test_pattern"])
    if "bc02.ldd" in targets:
        events = run("btcheck")
        if "BC02 config signals H4 reset cancel malformed features ok" in events:
            report["bluetooth"] = "virtual H4 reset, cancel, invalid length and feature response"
        elif not execute and "BC02 config signals H4 reset cancel ok" in events:
            report["bluetooth"] = "virtual H4 reset and cancel"
        else:
            raise RuntimeError("Missing BC02 H4 transfer confirmation")
        print("PASS BC02:", report["bluetooth"])
    if "pltwlanpdd.pdd" in targets:
        wlan = run("wlancheck")
        if "WLAN management scan completed" not in wlan or any(
            f"X6WLAN: physical unit {unit}" not in wlan for unit in [0, 1]
        ):
            raise RuntimeError("Missing WLAN port or scan confirmation")
        report["wlan_ports"] = "Ethernet and management, empty offline scan"
        print("PASS WLAN physical ports, initialization and offline scan")
    if "esound.ldd" in targets:
        audio = run("soundcheck")
        if "Sound 3200 bytes drained and odd length rejected" not in audio:
            raise RuntimeError("Missing legacy PCM confirmation")
        report["sound_played_bytes"] = 3200
        report["short_streams"] = "8/16 kHz stream ok" in audio
        if execute and not report["short_streams"]:
            raise RuntimeError("Missing 8/16 kHz streaming tests")
        print("PASS Sound drain, byte counter and length validation")
        if report["short_streams"]:
            print("PASS 8/16 kHz short streams")
    if "tracecoreostldd.ldd" in targets:
        if "OST chunk copy overflow wrap clear ok" not in run("ostcheck"):
            raise RuntimeError("Missing OST transfer confirmation")
        report["ost_chunk"] = "copy, overflow, wrap, clear"
        print("PASS OST shared trace buffer, overflow, wrap and clear")
    if "tcldd.ldd" in targets:
        if "trace activation deactivation cancel ok" not in run("tccheck"):
            raise RuntimeError("Missing trace activation confirmation")
        report["trace_subscription"] = "toggle and cancel"
        print("PASS channel-local trace activation, deactivation and cancellation")
    if "minkda.ldd" in targets:
        if "MINKDA subscribe duplicate cancel empty ok" not in run("crashcheck"):
            raise RuntimeError("Missing MINKDA subscription confirmation")
        report["crash_subscription"] = "cancelled"
        print("PASS guest MINKDA subscribe, duplicate rejection, cancel, empty record")
    if "eusbc.ldd" in targets:
        match = re.search(r"X6AUDIT: USB endpoints (\d+) state 0 descriptor 18", run("usbcheck"))
        if not match:
            raise RuntimeError("No guest USB descriptor confirmation")
        report["usb_endpoints"] = int(match[1])
        print("PASS USB client capabilities, detached state and device descriptor")
    report["after"] = factories()
    if execute:
        report["key_pairs"] = input_check(serial, execute)
        report["touch_press"] = True
    _, report["memory_after"] = session.link.request("mem", [])
    report["loader_rc"] = results
    if report["boot_sha256"] != hashlib.sha256((folder / "boot.elf").read_bytes()).hexdigest():
        raise RuntimeError("Boot image changed during audit")
    (out / "driver-audit.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Absent LDD/PDD files:", report["absent"], "platform DLLs:", report["missing_platforms"])
    if report["unlisted_absent"]:
        raise RuntimeError("Unexpected missing files: " + str(report["unlisted_absent"]))
    failed = {n: r for n, r in results.items() if r not in (0, -11)}
    if failed:
        raise RuntimeError(f"Loader failures: {failed}")
    print(
        f"PASS {len(results)} device loaders, {list(results.values()).count(-11)} already installed. Functionality requires separate tests."
    )
