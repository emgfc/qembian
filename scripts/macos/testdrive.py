"""Provision only the throwaway FAT32 test copy used by smoke.py."""

import struct
from agent import BUILD


def provision(work, audit=None):
    path = work / "nvmemory.img"
    if not work.parent.samefile(BUILD.parent) or not work.name.startswith("tmp") or path.is_symlink():
        raise ValueError("agent setup requires a temporary drive")
    with path.open("r+b") as f:
        header = f.read(512)
        sector, spc, reserved, fats = struct.unpack_from("<HBHB", header, 11)
        size, sectors, _, _, root, info = struct.unpack_from("<IIHHIH", header, 32)
        if (sector, spc, fats) != (512, 8, 1) or not sectors or root < 2:
            raise ValueError("expected stock RM-559 FAT32 UDA")
        start = (reserved + sectors) * sector
        unit = sector * spc
        limit = (size * sector - start) // unit + 2
        f.seek(reserved * sector)
        fat = bytearray(f.read(sectors * sector))

        def next_cluster(c):
            return struct.unpack_from("<I", fat, 4 * c)[0] & 0xFFFFFFF

        def offset(c):
            if not 2 <= c < limit:
                raise ValueError("invalid drive cluster")
            return start + (c - 2) * unit

        def write(where, buf):
            f.seek(where)
            f.write(buf)

        def allocate(payload):
            count = max(1, (len(payload) + unit - 1) // unit)
            chain = []
            for c in range(2, limit):
                if not next_cluster(c):
                    chain.append(c)
                    if len(chain) == count:
                        break
            if len(chain) != count:
                raise ValueError("full drive")
            for i, (c, nxt) in enumerate(zip(chain, chain[1:] + [0xFFFFFFF])):
                struct.pack_into("<I", fat, c * 4, nxt)
                write(offset(c), payload[unit * i : unit * (i + 1)].ljust(unit, b"\0"))
            return chain[0]

        def row(name, c, n=0):
            return struct.pack("<11sB8xH4xHI", name.ljust(11, b" "), 32 if n else 16, c >> 16, c & 65535, n)

        def add(parent, name, content=None, long=None):
            c = parent
            seen = set()
            while c < 0xFFFFFF8:
                if c in seen:
                    raise ValueError("drive loop")
                seen.add(c)
                p = offset(c)
                f.seek(p)
                data = f.read(unit)
                for i in range(0, unit, 32):
                    if not data[i]:
                        if i + 32 * (3 if long else 1) > unit:
                            raise ValueError("not enough free entries")
                        if content:
                            child = allocate(content)
                        else:
                            child = allocate(b"")
                            write(
                                offset(child), row(b".", child) + row(b"..", 0 if parent == root else parent)
                            )
                        entry = row(name, child, len(content or b""))
                        if long:
                            checksum = 0
                            for b in name:
                                checksum = (((checksum & 1) << 7) + (checksum >> 1) + b) & 255
                            u = (long + "\0").encode("utf-16-le").ljust(52, b"\xff")
                            for seq in (1, 2):
                                v = u[(seq - 1) * 26 : seq * 26]
                                entry = (
                                    bytes([seq if seq == 1 else 0x42])
                                    + v[:10]
                                    + bytes([15, 0, checksum])
                                    + v[10:22]
                                    + bytes(2)
                                    + v[22:]
                                    + entry
                                )
                        write(p + i, entry)
                        return child
                    if data[i : i + 11].upper() == name.ljust(11, b" "):
                        if content or not data[i + 11] & 16:
                            raise ValueError("refusing to replace " + repr(name))
                        return (struct.unpack_from("<H", data, i + 20)[0] << 16) | struct.unpack_from(
                            "<H", data, i + 26
                        )[0]
                c = next_cluster(c)
            raise ValueError("no free directory slot")

        folder = add(add(root, b"SYS"), b"BIN")
        for name in (
            "x6audit",
            "devagent",
            "dafs",
            "sisinst",
            "x6clock",
            "pcmtest",
            "netap",
            "x6sensor",
            "x6reset",
        ):
            binary = audit if name == "x6audit" and audit else BUILD / (name + ".exe")
            add(folder, name.upper().encode().ljust(8) + b"EXE", binary.read_bytes())
        add(folder, b"HALSET~1EXE", (BUILD / "boothook.exe").read_bytes(), "HALSettings.exe")
        write(reserved * sector, fat)
        if 0 < info < reserved:
            write(info * sector + 488, b"\xff" * 8)
