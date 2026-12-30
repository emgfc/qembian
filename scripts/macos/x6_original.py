#!/usr/bin/env python3
"""Bind original RM-559 XIP code to an isolated Apple Silicon test ROM."""

import argparse
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import shutil
from struct import pack, pack_into, unpack_from
import boot
from compose import ROOT, OUT, VARIANT, device, romcompose

BASE = 0x80000000
MODEL = "nokia-x6-rm559"
FIRMWARE = "8b389eb114d36351836c7e62c4fcd45868f33ad2475a6ef7125f8248df479a59"
BOARD = "3b5f18a4c457b9b819ee63a507607fbdab3728aa07cb7237e9d84e4e7372e0be"
ROFS = "c5b7920dd89f0d2d565a67303ff9070f54b1c155b7ee6e29dd738cc4d13babd4"
DRIVERS = {"aamdaifdriver.ldd": 48, "esound.ldd": 38, "bc02.ldd": 72, "camldd.ldd": 58}


def checked(path, expected):
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Unverified image layout or version at {path}")
    return path


def exports(r, f):
    h = f["image"]
    return unpack_from("<%dI" % h["expcount"], r.d, h["expdir"] - BASE)


def index(files):
    return {Path(f["path"]).name.lower(): f for f in files if "image" in f}


PAIR = ("aamdaifdriver.ldd", "esound.ldd")


def build(factory_test=False, audio_pair=False):
    # The low XIP window, kernel ABI, original directory and boot extension
    # locations below are specific to this exact pair of input images.
    root = OUT.parent
    src = root / "rom" / MODEL
    out = (
        root
        / "x6-original"
        / ("audio-pair" if audio_pair else "factories" if factory_test else "rom")
        / MODEL
    )
    if out.exists():
        raise FileExistsError(f"Keep or move the existing experiment before rebuilding: {out}")
    path = Path(device.paths(device.load("x6"))["core_flat"])
    _, stock, files = romcompose.load(checked(path, FIRMWARE))
    old = index(files)
    base, board, files = romcompose.load(checked(src / "candidate.img", BOARD))
    new = index(files)
    rom = bytearray(base)
    orig = exports(stock, old["ekern.exe"])
    host = exports(board, new["ekern.exe"])
    kernel = new["ekern.exe"]["image"]
    slots = {}
    report = {}

    def vacant(addr, data):
        p = addr - BASE
        if not (0x40000 < p and p + len(data) <= 0x2B0000) or any(rom[p : p + len(data)]):
            raise ValueError(f"Occupied or invalid stock region {addr:#x}")
        rom[p : p + len(data)] = data

    for name, expected in DRIVERS.items():
        if not factory_test and name not in (PAIR if audio_pair else PAIR[:1]):
            continue
        f, g = old[name], new[name]
        a, h = f["addr"], f["image"]
        if h["deps"] != [old["ekern.exe"]["addr"]] or h["code"] != a + 120:
            raise ValueError("Unexpected dependencies for " + name)
        # Firmware kernel calls use prelinked ARM LDR pc stubs. Branch from
        # each old EKERN entry to a local literal veneer for its ABI ordinal.
        # This leaves the original driver's executable bytes untouched.
        count = 0
        for p in range(h["code"], h["code"] + h["codesize"] - 4, 4):
            if stock.u32(p) != 0xE51FF004:
                continue
            count += 1
            addr = stock.u32(p + 4)
            ordinal = orig.index(addr)
            target = host[ordinal]
            if not kernel["code"] <= target < kernel["code"] + kernel["codesize"]:
                raise ValueError("No matching kernel export")
            if addr in slots:
                continue
            stub = BASE + 0xB0000 + 8 * len(slots)
            delta = stub - addr - 8
            if delta % 4 or abs(delta) >= 0x2000000:
                raise ValueError("Invalid ARM branch")
            vacant(addr, pack("<I", 0xEA000000 | ((delta // 4) & 0xFFFFFF)))
            vacant(stub, pack("<II", 0xE51FF004, target))
            slots[addr] = target
        if count != expected:
            raise ValueError("Unexpected import count for " + name)
        block = bytearray(stock.bytes(a, f["size"] + 120))
        pack_into("<I", block, h["dllref"] + 4 - a, new["ekern.exe"]["addr"])
        pack_into("<II", block, 100, 0, VARIANT)
        vacant(a, block)
        if name == "camldd.ldd":
            # Reserve this XIP module's fixed four-byte BSS at 0xc8097030.
            if (h["databsslin"], h["totaldata"]) != (0xC8097030, 4):
                raise ValueError("Unexpected camera state")
            pack_into("<I", rom, 200, 0x97040)
        elif h["totaldata"]:
            raise ValueError("Unmapped driver data")
        desc = pack("<IIBB", g["size"], g["addr"], g["att"], len(name)) + name.encode("utf-16le")
        if base.count(desc) != 2:
            raise ValueError("Unexpected directory mirrors")
        entry = base.rindex(desc)  # active merged directory
        pack_into("<II", rom, entry, f["size"], a)
        if name == "aamdaifdriver.ldd":
            ptr = board.extension
            while ptr:
                last = board.u32(ptr + 4)
                ptr = board.image(last)["nextext"]
            pack_into("<I", rom, last - BASE + 100, BASE + entry)
        report[name] = dict(
            address=hex(a),
            imports=count,
            code_bytes=h["codesize"],
            code_sha256=sha256(stock.bytes(h["code"], h["codesize"])).hexdigest(),
        )
    checked(src / "candidate.img.rofs", ROFS)
    out.mkdir(parents=True, exist_ok=False)
    (out / "candidate.img").write_bytes(rom)
    shutil.copyfile(src / "candidate.img.rofs", out / "candidate.img.rofs")
    elf = boot.prepare(out).read_bytes()
    _, _, entries = romcompose.load(out / "candidate.img")
    selected = index(entries)
    for name, row in report.items():
        f = selected[name]
        p = 4096 + f["image"]["code"] - BASE
        if (
            hex(f["addr"]) != row["address"]
            or sha256(elf[p : p + row["code_bytes"]]).hexdigest() != row["code_sha256"]
        ):
            raise ValueError("Original executable did not survive composition")
    proof = dict(
        boot_sha256=sha256(elf).hexdigest(),
        stock_core_sha256=FIRMWARE,
        base_candidate_sha256=BOARD,
        kernel_targets=len(slots),
        drivers=report,
    )
    (out / "bindings.json").write_text(json.dumps(proof, indent=2) + "\n")
    print(out, proof["boot_sha256"])


def verify_boot(folder, factories, pair=False):
    proof = json.loads((folder / "bindings.json").read_text())
    checked(folder / "boot.elf", proof["boot_sha256"])
    checked(folder / "candidate.img.rofs", ROFS)
    stock = checked(Path(device.paths(device.load("x6"))["core_flat"]), FIRMWARE)
    _, original, files = romcompose.load(stock)
    old = index(files)
    elf = (folder / "boot.elf").read_bytes()
    active = {Path(f["path"]).name.lower(): f for f in boot.romimg.Rom(elf[4096:]).walk()}
    for name in DRIVERS if factories else PAIR if pair else PAIR[:1]:
        h = old[name]["image"]
        offset = 4096 + h["code"] - BASE
        if active[name]["addr"] != old[name]["addr"] or elf[
            offset : offset + h["codesize"]
        ] != original.bytes(h["code"], h["codesize"]):
            raise ValueError("Unexpected ROM driver " + name)
        print("Verified original code", name, h["codesize"], "bytes")


def check_audio_run(folder, trace, out, duration=500):
    """Require translated stock blocks and check both channels in 5 ms windows."""
    from playback_check import analyze

    drivers = json.loads((folder / "bindings.json").read_text())["drivers"]
    pcs = {int(x, 16) for x in re.findall(rb"^0x([0-9a-f]+):", trace.read_bytes(), re.M)}
    counts = {}
    for name, row in drivers.items():
        base = int(row["address"], 16) + 120
        counts[name] = sum(base <= p < base + row["code_bytes"] for p in pcs)
    pair = set(drivers) == set(PAIR)
    stereo = analyze(out / "play.wav", edges=pair)
    result = dict(translated_addresses=counts, channels=stereo, requested_ms=duration)
    if pair:
        # QEMU exec traces log entries into translated blocks. Do not
        # attribute the startup probes to the later stream.
        lo, mid, hi = json.loads((out / "pcm-offsets.json").read_text())
        buf = trace.read_bytes()
        if not 0 <= lo <= mid <= hi <= len(buf):
            raise RuntimeError("Invalid trace boundaries")

        def hits(window):
            addrs = [int(x, 16) for x in re.findall(rb"^Trace [0-9]+: .*?\[\w+/(\w+)/", window, re.M)]
            result = {}
            for name, row in drivers.items():
                start = int(row["address"], 16) + 120
                within = [x for x in addrs if start <= x < start + row["code_bytes"]]
                result[name] = dict(block_entries=len(within), distinct=len(set(within)))
            return result

        result["idle"] = hits(buf[lo:mid])
        result["test"] = hits(buf[mid:hi])
        print("Driver activity during PCM check", result["test"])
        if not result["test"]["aamdaifdriver.ldd"]["block_entries"]:
            raise RuntimeError("No Nokia MdaifDriver execution observed during PCM")
    (out / "original-audio.json").write_text(json.dumps(result, indent=2) + "\n")
    if not counts or not all(counts.values()):
        raise RuntimeError("Missing original driver trace")
    if any(
        ch.get("interruptions_ms")
        or ch.get("other_tone_ms")
        or abs(ch.get("longest_clean_ms", 0) - duration) > 20
        for ch in stereo.values()
    ):
        raise RuntimeError("Incomplete stereo signal. See original-audio.json")
    if pair:
        lengths = {side: ch["envelope_ms"] for side, ch in stereo.items()}
        print("Measured 1 kHz duration in ms", lengths)
        if any(abs(ms - duration) > 1 for ms in lengths.values()):
            raise RuntimeError("PCM onset or tail loss. See original-audio.json")
    print("PASS stock driver trace and stereo tone", counts)


def probe_factories(session, serial, out, pair=False):
    drivers = PAIR if pair else DRIVERS
    results = {}
    for name in drivers if pair else [*drivers, "legacy"]:
        start = serial.stat().st_size
        rc = session.launch(r"C:\sys\bin\x6audit.exe", name, timeout=20)
        rows = [
            line
            for line in serial.read_bytes()[start:].decode("ascii", "replace").splitlines()
            if line.startswith("OEM:")
        ]
        results[name] = dict(exit=rc, messages=rows)
        print(name, rc, *rows, flush=True)
    (out / "factory-results.json").write_text(json.dumps(results, indent=2) + "\n")
    if any(
        results[n]["exit"]
        or len(results[n]["messages"]) < 3
        or not any(" handle 0" in line for line in results[n]["messages"])
        for n in drivers
    ):
        raise RuntimeError("Incomplete original factory probe")
    if pair:
        print("PASS both Nokia sound factories opened")
        return
    print("PASS four factory queries. Legacy channel open returned", results["legacy"]["exit"])


if __name__ == "__main__":
    os.chdir(ROOT)
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    choices = parser.add_mutually_exclusive_group()
    choices.add_argument("--audio-pair", action="store_true", help="Both original audio drivers")
    choices.add_argument("--factories", action="store_true", help="Separate three additional driver probes")
    args = parser.parse_args()
    build(args.factories, args.audio_pair)
