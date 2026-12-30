#!/usr/bin/env python3
"""Generate an experimental ARM1136 boot ELF from a private X6 candidate."""

import os, subprocess
from struct import pack, pack_into
from compose import roundup, VARIANT, romimg, device, ROOT, OUT, e32
from arm_link import link

RAM = 128 << 20
MB = 1 << 20
PAGE = 4096
ROM = 0x80000000
SUP = 0xC0000000
DIR = 0xC1000000
PT = 0xC2000000
KDATA = 0xC8000000
START = 0x10000


def prepare(folder):
    data = bytearray((folder / "candidate.img").read_bytes())
    r = romimg.Rom(data)
    k = r.image(r.u32(r.primary + 4))
    if (r.base, r.kerndata, k["databsslin"]) != (ROM, KDATA, KDATA) or any(
        data[:124] + data[START : START + PAGE]
    ):
        raise ValueError("unexpected snapshot layout")
    pd = roundup(len(data), MB)
    heap = 0x20000
    stack = KDATA + roundup(r.svdata, PAGE) + roundup(k["stack"], PAGE)
    if pd >= RAM or not KDATA < stack < r.kernlimit - heap:
        raise ValueError("invalid kernel footprint")
    data.extend(bytes(pd - len(data) + 0x4000))

    def word(p, v):
        pack_into("<I", data, p, v)

    def alloc():
        pos = len(data)
        if pos + PAGE > RAM:
            raise ValueError("X6 RAM exceeded")
        data.extend(bytes(PAGE))
        return pos

    # One privileged transition section, removed by boot.S before kernel entry.
    word(pd, 0x402)
    for phys in range(0, pd, MB):
        word(pd + ((ROM + phys) >> 20) * 4, phys | 0x8802)
    tables = {}
    pages = {}

    def page(va, pa=None, attr=0x12):
        if va % PAGE or va in pages:
            raise ValueError(hex(va))
        index = va >> 20
        if index not in tables:
            i = len(tables)
            if i % 4 == 0:
                cluster = alloc()
            else:
                cluster = next(reversed(tables.values())) & -PAGE
            table = cluster + (i % 4) * 1024
            tables[index] = table
            word(pd + index * 4, table | 1)
            if i % 4 == 0:
                page(PT + i * 1024, cluster)
        phys = alloc() if pa is None else pa
        word(tables[index] + 4 * ((va >> 12) & 255), phys | attr)
        pages[va] = phys
        return phys

    # MmuBase::Init2 discovers page table clusters through table zero.
    first = alloc()
    tables[PT >> 20] = first
    word(pd + (PT >> 20) * 4, first | 1)
    page(PT, first)
    for i in range(4):
        page(DIR + i * PAGE, pd + i * PAGE)
    sup = page(SUP)
    cpu = page(SUP + PAGE)
    page(SUP + 0xF000)
    bitmap = page(SUP + 0x30000)
    for i in range(pd >> 19, RAM >> 19):
        page(0xFC000000 + i * PAGE)
        data[bitmap + i // 8] |= 1 << (i % 8)
    for i in (0x40000, 0x80000):
        page(SUP + i)
    for i in range(30):
        page(0xC6000000 + i * PAGE, 0xC0000000 + i * PAGE)
    for va in range(KDATA, stack + heap, PAGE):
        page(va)
    for i in range(k["datasize"]):
        data[pages[KDATA + (i & -PAGE)] + i % PAGE] = data[k["data"] - ROM + i]
    fields = [
        0,
        pd,
        RAM - pd,
        DIR,
        0,
        SUP + 0x1900,
        SUP + 0x1800,
        0,
        ROM,
        0x80000000,
        0,
        SUP + PAGE,
        VARIANT,
        r.primary,
        heap,
        0,
        0,
        SUP + 0xF000,
        r.rootlist,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
    ]
    for i in range(4):
        va = SUP + 0x39000 + i * 2 * PAGE
        page(va)
        fields.extend([va, PAGE])
    fields.extend([0, 0, 0, 0, 0, 0xFFFFFFFF, 0])
    pack_into("<41I", data, sup, *fields)
    pack_into("<4I", data, cpu + 0x800, 0, pd, 0x405, ROM)
    pack_into("<2I", data, cpu + 0x900, pd, RAM - pd)
    elf = e32.Elf(OUT / "ekern.elf")
    if elf.entry - e32.CODE + k["code"] != k["entry"]:
        raise ValueError("kernel differs from candidate")
    if elf.symbols["__this_must_go_at_the_beginning_of_the_kernel_image"] != e32.CODE:
        raise ValueError("ARM exception vectors are misplaced")
    page(0xFFFF0000, k["code"] - ROM, attr=0x212)
    subprocess.run(
        [
            "clang",
            "--target=arm-none-eabi",
            "-mcpu=arm1136jf-s",
            "-c",
            "scripts/macos/boot.S",
            f"-DPD_PHYS={pd}",
            f"-DSTACK={stack}",
            f"-DENTRY={k['entry']}",
            "-o",
            folder / "boot.o",
        ],
        check=True,
    )
    link(
        [
            "-Ttext=" + hex(START),
            "--entry=_start",
            "--oformat=binary",
            folder / "boot.o",
            "-o",
            folder / "boot.bin",
        ]
    )
    code = (folder / "boot.bin").read_bytes()
    if not 0 < len(code) <= PAGE:
        raise ValueError("bad startup size")
    data[START : START + len(code)] = code
    word(0, 0xEA000000 | ((START - 8) // 4))
    header = pack(
        "<16sHHIIIIIHHHHHH", b"\x7fELF\1\1\1", 2, 40, 1, START, 52, 0, 0x05000000, 52, 32, 1, 0, 0, 0
    )
    ph = pack("<8I", 1, PAGE, 0, 0, len(data), len(data), 7, PAGE)
    dest = folder / "boot.elf"
    with dest.open("wb") as f:
        f.write((header + ph).ljust(PAGE, b"\0"))
        f.write(data)
    rofs = folder / "boot.elf.rofs"
    if rofs.is_symlink():
        rofs.unlink()
    rofs.symlink_to("candidate.img.rofs")
    print(f"ARM bootstrap, kernel {k['entry']:#x}, {pd // MB} MiB RAM-as-ROM, {(RAM - pd) // MB} MiB managed")
    return dest


if __name__ == "__main__":
    os.chdir(ROOT)
    prepare(OUT.parent / "rom" / device.load("x6")["_id"])
