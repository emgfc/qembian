#!/usr/bin/env python3
"""Post-link Qembian's ARM EABI kernel modules to uncompressed E32 V images."""

from collections import defaultdict, namedtuple
import binascii
import json
import re
from struct import pack, unpack_from, iter_unpack, pack_into
import sys
import zlib
from ekern import ROOT, OUT, PORT, EKA

sys.path.insert(0, str(ROOT / "tools"))
import device, e32load

CODE, DATA = 0x8000, 0x400000
Section = namedtuple("Section", "name type flags addr offset size link info align entsize")
Symbol = namedtuple("Symbol", "name value size info other section")


def word(n):
    return pack("<I", n & 0xFFFFFFFF)


def align(b):
    return b + bytes(-len(b) % 4)


class Elf:
    def __init__(self, path):
        buf = self.buf = path.read_bytes()
        if buf[:6] != b"\x7fELF\x01\x01" or unpack_from("<HH", buf, 16) != (3, 40):
            raise ValueError(f"expected ARM shared object at {path}")
        self.entry, _, off = unpack_from("<III", buf, 24)
        stride, n, idx = unpack_from("<HHH", buf, 46)
        raw = [Section(*unpack_from("<10I", buf, off + i * stride)) for i in range(n)]
        self.sections = [s._replace(name=self.string(raw[idx], s.name)) for s in raw]
        self.byname = {s.name: s for s in self.sections}
        self.symbols = (
            {s.name: s.value for s in self.table(".symtab") if s.section} if ".symtab" in self.byname else {}
        )
        self.dyn = self.table(".dynsym")

    def bytes(self, sec):
        return self.buf[sec.offset : sec.offset + sec.size]

    def string(self, sec, index):
        start = sec.offset + index
        return self.buf[start : self.buf.index(b"\0", start, sec.offset + sec.size)].decode("latin1")

    def table(self, name):
        sec = self.byname[name]
        return [
            Symbol(self.string(self.sections[sec.link], v[0]), *v[1:])
            for v in iter_unpack("<IIIBBH", self.bytes(sec))
        ]


def reloc_table(entries):
    pages = defaultdict(list)
    for offset, kind in sorted(entries.items()):
        if offset % 4:
            raise ValueError("misaligned ARM relocation")
        pages[offset & ~4095].append((kind << 12) | (offset & 4095))
    result = bytearray()
    for page, values in pages.items():
        block = align(pack(f"<{len(values)}H", *values))
        result += word(page) + word(len(block) + 8) + block
    return word(len(result)) + word(len(entries)) + result if result else b""


def imports(refs):
    if not refs:
        return b""
    start = 4 + sum(8 + 4 * len(v) for v in refs.values())
    rows, names = bytearray(), bytearray()
    for dll, items in sorted(refs.items()):
        rows += word(start + len(names)) + word(len(items)) + b"".join(map(word, sorted(items)))
        names += dll.encode("ascii") + b"\0"
    body = align(rows + names)
    return word(len(body) + 4) + body


def read_def(path):
    result = []
    for line in path.read_text().splitlines():
        m = re.match(r"^\s*(\S+)\s+@\s+(\d+)\b", line)
        if m:
            if int(m[2]) != len(result) + 1:
                raise ValueError(f"non-contiguous ordinals in {path}")
            result.append(None if "ABSENT" in line.split(";")[0] else m[1])
    return result


def definition(name, kind):
    if name == "hostbridge":
        return read_def(ROOT / "src/standins/hostbridge/hostbridge_lddu.def")
    if name == "kasyborg":
        return read_def(PORT / "eabi/kasyborg.def")
    if name in ("ekern", "elocd", "exmoncommon", "kdebug", "usbcc"):
        return read_def(EKA / f"eabi/{name}u.def")
    if kind == "ldd":
        return ["_Z19CreateLogicalDevicev"]
    if kind == "pdd":
        return ["_Z20CreatePhysicalDevicev"]
    return []


def convert(elf, info, exports, providers):
    sections = [s for s in elf.sections if s.flags & 2 and s.size]
    # Generated lld metadata follows the last executable/read-only section.
    ro = [s for s in sections if s.addr < DATA and s.type in (1, 14, 15, 0x70000001)]
    end = max(s.addr + s.size for s in ro)
    data_end = max([DATA] + [s.addr + s.size for s in sections if s.addr >= DATA and s.type != 8])
    bss_end = max([DATA] + [s.addr + s.size for s in sections if s.addr >= DATA])
    if not CODE <= elf.entry < end or end >= DATA or bss_end - DATA > 0x100000:
        raise ValueError("unexpected kernel linker layout")
    code = align(bytearray(end - CODE))
    data = align(bytearray(data_end - DATA))
    bss = max(0, bss_end - DATA - len(data))
    for s in ro + [s for s in sections if s.addr >= DATA and s.type != 8]:
        buf, base = (code, CODE) if s.addr < DATA else (data, DATA)
        if s.addr < base or s.addr + s.size > base + len(buf):
            raise ValueError(s.name)
        buf[s.addr - base : s.addr - base + s.size] = elf.bytes(s)
    cr, dr, refs = {}, {}, defaultdict(list)

    def classify(value):
        if CODE <= value <= CODE + len(code):
            return 1
        if DATA <= value <= DATA + len(data) + bss:
            return 2
        raise ValueError(f"invalid relocation target {value:#x}")

    seen = set()
    for s in sections:
        if s.type != 9:
            continue
        for address, rel in iter_unpack("<II", elf.bytes(s)):
            if address in seen:
                raise ValueError("duplicate relocation")
            seen.add(address)
            typ = rel & 255
            buf, base, table = (data, DATA, dr) if address >= DATA else (code, CODE, cr)
            off = address - base
            if not 0 <= off <= len(buf) - 4 or off % 4:
                raise ValueError(f"relocation outside image {address:#x}")
            (val,) = unpack_from("<I", buf, off)
            if typ == 23:
                # The last allocated ELF section is metadata dropped from E32.
                if val == elf.symbols.get("Image$$ER_RO$$Limit") and val > end:
                    val = CODE + len(code)
                    pack_into("<I", buf, off, val)
                table[off] = classify(val)
            elif typ in (2, 21, 22) and base == CODE:
                sym = elf.dyn[rel >> 8]
                if sym.name not in providers and sym.info >> 4 == 2 and not sym.section:
                    pack_into("<I", code, off, 0)
                    continue
                dll, ordinal = providers[sym.name]
                delta = val if typ == 2 else 0
                if not (delta <= 32767 or delta >= 0xFFFF8000):
                    raise ValueError("import addend overflow")
                pack_into("<I", code, off, ((delta & 65535) << 16) | ordinal)
                refs[dll].append(off)
            else:
                raise ValueError(f"unsupported relocation {typ} at {address:#x}")
    bitmap = bytearray([255] * ((len(exports) + 7) // 8)) if None in exports else bytearray()
    exp_start = len(code)
    for i, name in enumerate(exports):
        if name is None:
            bitmap[i // 8] &= ~(1 << (i % 8))
        target = elf.entry if name is None else elf.symbols[name]
        cr[len(code)] = classify(target)
        code += word(target)
    exe = info["kind"] == "exe"
    u2, u3 = info["uid"]
    if info["kind"] == "pdd" and u2 == 0x100039CF:
        u2 = 0x100039D0  # Unicode physical device UID, e32uid.h
    if not u2 and not info.get("app"):
        u2 = {"ldd": 0x100000AF, "pdd": 0x100039D0, "kext": 0x1000008D, "var": 0x1000008D}.get(
            info["kind"], 0
        )
    ids = pack("<III", 0x1000007A if exe else 0x10000079, u2, u3)
    crc = binascii.crc_hqx(ids[::2], 0) | (binascii.crc_hqx(ids[1::2], 0) << 16)
    hsize = (155 + max(1, len(bitmap)) + 3) & ~3
    header = bytearray(hsize)
    header[:20] = ids + word(crc) + b"EPOC"
    flags = 0x12000028 | (0 if exe else 1)
    pack_into("<7I", header, 20, 0xC90FDAA2, 0xA0000, 0, 0x00010002, 0, 0, flags)
    pack_into(
        "<15I",
        header,
        48,
        len(code),
        len(data),
        0x8000 if exe else 0,
        0xFFC000 if exe else 0,
        4096,
        bss,
        elf.entry - CODE,
        CODE,
        DATA,
        len(refs),
        hsize + exp_start if exports else 0,
        len(exports),
        len(code),
        hsize,
        hsize + len(code) if data else 0,
    )
    body = code + data
    for offset, blob in [(108, imports(refs)), (112, reloc_table(cr)), (116, reloc_table(dr))]:
        if blob:
            pack_into("<I", header, offset, hsize + len(body))
            body += blob
    pack_into("<HH5I", header, 120, 350, 0x2001, len(body), u3, 0x70000001, 0xFFFFF, 0)
    if info.get("app"):
        pack_into("<III", header, 56, 0x1000, 0x400000, 0x8000)
        pack_into(
            "<5I",
            header,
            128,
            info.get("sid", u3),
            0,
            info["caps"],
            0,
            (elf.symbols["Symbian$$CPP$$Exception$$Descriptor"] - CODE) | 1,
        )
    pack_into("<HB", header, 152, len(bitmap), int(bool(bitmap)))
    header[155 : 155 + len(bitmap)] = bitmap
    pack_into("<I", header, 20, zlib.crc32(header, 0xFFFFFFFF) ^ 0xFFFFFFFF)
    result = bytes(header + body)
    h, img = e32load.parse_bytes(result)
    for key, table in [("codereloff", cr), ("datareloff", dr)]:
        parsed = {off: t >> 12 for off, t in e32load.relocs(img, h[key])}
        if parsed != table:
            raise ValueError("relocation round trip failed")
    return result, sum(map(len, refs.values()))


def build(prof):
    drivers = OUT.parent / "drivers" / prof["_id"]
    dest = drivers / "e32"
    dest.mkdir(exist_ok=True)
    mods = {"ekern": (OUT / "ekern.elf", dict(kind="exe", uid=[0x1000008B, 0x100041AF]))}
    for name in json.loads((drivers / "modules.json").read_text()):
        mod = drivers / name
        mods[name] = (mod / "module.elf", json.loads((mod / "info.json").read_text()))
    providers = {}
    for name, (_, info) in mods.items():
        ext = {"kext": "dll", "var": "dll"}.get(info["kind"], info["kind"])
        info["file"] = f"{name}.{ext}"
        for i, sym in enumerate(definition(name, info["kind"]), 1):
            if sym and sym not in ("_Z19CreateLogicalDevicev", "_Z20CreatePhysicalDevicev"):
                providers[sym] = (f"{name}{{000a0000}}[{info['uid'][1]:08x}].{ext}", i)
    total = 0
    for name, (path, info) in mods.items():
        elf = Elf(path)
        payload, count = convert(elf, info, definition(name, info["kind"]), providers)
        if info["kind"] in ("ldd", "pdd"):
            h, _ = e32load.parse_bytes(payload)
            func = "_Z19CreateLogicalDevicev" if info["kind"] == "ldd" else "_Z20CreatePhysicalDevicev"
            if not h["expdircount"] or unpack_from("<I", payload, h["expdiroff"])[0] != elf.symbols[func]:
                raise ValueError(f"{name}: incorrect device factory ordinal")
        (dest / info["file"]).write_bytes(payload)
        total += count
    print(f"{len(mods)} E32 images, {total} import fixups, {len(providers)} distinct provider symbols")
    return dest, {name: info for name, (_, info) in mods.items()}


if __name__ == "__main__":
    build(device.load(sys.argv[1]))
