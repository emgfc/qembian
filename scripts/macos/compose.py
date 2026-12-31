#!/usr/bin/env python3
"""Assemble and audit the Syborg kernel side. Keep unbootstrapped images out of the phone."""

from pathlib import Path
from struct import pack_into, unpack_from
import os
import sys
import zlib
import e32
from e32 import device, e32load, ROOT, OUT
import romcompose, romimg as romimg

VARIANT = 0x0B0A0001
HEADER = 120
FLAGS = {"primary": 0x80000000, "variant": 0x40000000, "extension": 0x20000000, "device": 0x10000000}


def roundup(n, size=16):
    return (n + size - 1) & -size


def order(profile):
    ext = "extension"
    yield "primary", "ekern", "ekern"
    yield ext, "btracex", "btracex"
    yield "variant", "kasyborg", "kasyborg"
    for key in ["exmoncommon", "exmondebug", "kdebug"]:
        yield ext, key, key
    yield ext, device.get(profile, "kernel.lcd.target"), "lcd"
    yield "device", "euart1", "euart1"
    for spec in device.standins_of(profile):
        kind = ext if spec["kind"] in ("extension", "kext", "kext-ldd") else "device"
        yield kind, spec["name"], spec.get("rom_name", spec["name"])
    yield "device", "ecomm", "ecomm"
    for key in ["elocd", "medint", "exstart", "ekeyb", "mednvmemory"]:
        if key == "mednvmemory" and any(s["name"] == "mednand" for s in device.standins_of(profile)):
            continue
        yield ext, key, key


def decode(raw):
    h, img = e32load.parse_bytes(raw)
    header = bytearray(raw[: h["codeoff"]])
    pack_into("<I", header, 20, 0xC90FDAA2)
    if h["hdrcrc"] != (zlib.crc32(header, 0xFFFFFFFF) ^ 0xFFFFFFFF) or len(raw) != len(header) + h["uncomp"]:
        raise ValueError("E32 integrity failure")
    code = bytearray(img[h["codeoff"] : h["codeoff"] + h["codesize"]])
    data = bytearray(img[h["dataoff"] : h["dataoff"] + h["datasize"]])
    return h, code, data


class Module:
    def __init__(self, directory, info, kind, name, alias):
        self.kind, self.name = kind, name
        self.path = "Sys/Bin/" + alias + Path(info["file"]).suffix
        self.raw = (directory / info["file"]).read_bytes()
        h, self.code, self.data = decode(self.raw)
        self.h = h
        self.rw = roundup(h["bss"] + len(self.data), 4)
        self.exp = h["expdiroff"] - h["codeoff"] if h["expdircount"] else 0
        self.deps = []

    def relocate(self):
        h = self.h
        for buf, key in [(self.code, "codereloff"), (self.data, "datareloff")]:
            for off, kind in e32load.relocs(self.raw, h[key]):
                delta = {0x1000: self.base - h["codebase"], 0x2000: self.ram - h["database"]}[kind]
                (v,) = unpack_from("<I", buf, off)
                pack_into("<I", buf, off, v + delta)

    def bind(self, modules):
        p = origin = self.h["importoff"]
        if not p:
            return 0
        (length,) = unpack_from("<I", self.raw, p)
        p += 4
        count = 0
        for _ in range(self.h["dllrefcount"]):
            loc, n = unpack_from("<II", self.raw, p)
            p += 8
            start = origin + loc
            provider = self.raw[start : self.raw.index(b"{", start, origin + length)].decode()
            other = modules[provider]
            self.deps.append(other.header)
            for off in unpack_from(f"<{n}I", self.raw, p):
                ordinal, delta = unpack_from("<Hh", self.code, off)
                if not 0 < ordinal <= other.h["expdircount"]:
                    raise ValueError(f"invalid import {provider} #{ordinal}")
                (ptr,) = unpack_from("<I", other.code, other.exp + 4 * (ordinal - 1))
                if (
                    not other.base <= ptr < other.base + len(other.code)
                    and not other.ram <= ptr < other.ram + other.rw
                ):
                    raise ValueError(f"invalid export {ptr:#x}")
                pack_into("<I", self.code, off, ptr + delta)
                count += 1
            p += 4 * n
        return count

    def write(self, rom, b, next_entry):
        h = self.h
        table = self.base + len(self.code) + len(self.data)
        bits = FLAGS[self.kind] | (h["flags"] & 0xFF) | 0x102
        if self.deps:
            bits |= 0x800000
        if self.rw:
            bits |= 0x1000000
            if self.kind in ("primary", "device"):
                bits |= 0x4000000
            if self.kind == "device":
                bits |= 0x2000000
        fields = [h[k] for k in ("uid1", "uid2", "uid3", "uidck")]
        fields += [
            self.base + h["entry"],
            self.base,
            self.base + len(self.code),
            len(self.code),
            h["textsize"],
            len(self.data),
            h["bss"],
            h["heapmin"],
            h["heapmax"],
            h["stack"],
            table if self.deps else 0,
            h["expdircount"],
            self.base + self.exp if self.exp else 0,
        ]
        fields += list(unpack_from("<4I", self.raw, 128))
        fields += [
            h["toolsver"],
            bits,
            350,
            self.ram if self.rw else 0,
            next_entry,
            VARIANT,
            self.rw,
            h["modver"],
            0,
        ]
        pack_into("<30I", rom, self.header - b, *fields)
        rom[self.base - b : table - b] = self.code + self.data
        if self.deps:
            pack_into("<HH" + "I" * len(self.deps), rom, table - b, 0, len(self.deps), *self.deps)


def layout(profile, ps, out):
    directory, info = e32.build(profile)
    mods = {key: Module(directory, info[key], kind, key, alias) for kind, key, alias in order(profile)}
    if set(mods) != set(info):
        raise ValueError("baseport and selected modules differ")
    b = device.get(profile, "firmware.rom.base")
    ram = device.get(profile, "firmware.rom.kernel_data")
    romcompose.B = b
    cursor = b + Path(ps["core_flat"]).stat().st_size
    initial = ram
    for mod in mods.values():
        mod.base = roundup(cursor + HEADER, 16384 if mod.kind == "primary" else 16)
        mod.header = mod.base - HEADER
        mod.ram = ram
        ram += roundup(mod.rw)
        cursor = mod.base + len(mod.code) + len(mod.data) + 4 + 4 * mod.h["dllrefcount"]
        mod.relocate()
    fixes = sum(mod.bind(mods) for mod in mods.values())
    rom = bytearray(roundup(cursor - b, 4096))
    entries = [(m.path, m.header, len(m.code) + len(m.data), 0x81) for m in mods.values()]
    dirs, root, addr = romcompose.emit_dirs(romcompose.build_tree(entries), b + 0x20000)
    if len(dirs) > 0x8000:
        raise ValueError("directory exceeds reserved space")
    rom[0x20000 : 0x20000 + len(dirs)] = dirs
    pack_into("<III", rom, 0x28000, 1, VARIANT, root)
    ext = [m for m in mods.values() if m.kind == "extension"]
    nxt = {m.name: addr[n.path] for m, n in zip(ext, ext[1:])}
    for mod in mods.values():
        mod.write(rom, b, nxt.get(mod.name, 0))
    # This intermediate image deliberately lacks a reset vector until the ARM
    # bootstrap is assembled. Never advertise it as a bootable hybrid.img.
    fields = {
        140: b,
        144: len(rom),
        148: b + 0x28000,
        152: initial,
        156: initial + 0x1100000,
        160: addr[mods["ekern"].path],
        192: 512,
        200: ram - initial,
        204: addr[mods["kasyborg"].path],
        208: addr[ext[0].path],
        220: 0x40000000,
        232: 0x100,
        240: len(rom),
        244: len(rom),
    }
    for off, val in fields.items():
        pack_into("<I", rom, off, val)
    out.write_bytes(rom)
    print(f"Linked {fixes} imports, {len(ext)} extensions, {ram - initial} bytes of supervisor data")
    return mods


def main():
    os.chdir(ROOT)
    prof = device.load(sys.argv[1])
    ps = device.paths(prof)
    issues = device.identity_problems(prof, device.firmware_facts(ps["dir"]))
    if issues:
        raise ValueError(issues)
    dest = OUT.parent / "rom" / prof["_id"]
    dest.mkdir(exist_ok=True, parents=True)
    kernel = dest / "kernel-side.img"
    mods = layout(prof, ps, kernel)
    result = dest / "candidate.img"
    device.build(prof, out=str(result), standins=False, hosted_kernel=str(kernel))
    data, rom, files = romcompose.load(result)
    byname = {f["path"].lower(): f for f in files}
    for m in mods.values():
        entry = byname[m.path.lower()]
        if entry["addr"] != m.header or entry["image"]["code"] != m.base:
            raise ValueError(m.path)
    for field in [rom.primary, rom.variant, rom.secondary]:
        if rom.u32(field + 4) not in {f["addr"] for f in files}:
            raise ValueError("bad directory pointer")
    n = 0
    ptr = rom.extension
    while ptr and n <= len(mods):
        ptr = rom.image(rom.u32(ptr + 4))["nextext"]
        n += 1
    if ptr or n != sum(m.kind == "extension" for m in mods.values()):
        raise ValueError("extension list is incomplete")
    print(f"Validated {len(files)} ROM entries, {len(data)} bytes. Static candidate only.")


if __name__ == "__main__":
    main()
