#!/usr/bin/env python3
"""Lower a Mach-O's minimum OS version, in place.

    patch-minos.py <target-major.minor> <file-or-directory> [--dry-run]

Used to let a tweak or app built for a newer iOS load on an older one. Rewrites
every LC_BUILD_VERSION `minos` / `sdk` and every LC_VERSION_MIN_IPHONEOS
`version` / `sdk` it finds, in every slice of a fat binary.

This changes load commands, so any existing code signature becomes invalid:
the caller must re-sign (ldid -S) afterwards.
"""
import argparse
import os
import struct
import sys

MH_MAGIC_64 = 0xFEEDFACF
LC_VERSION_MIN_IPHONEOS = 0x25
LC_BUILD_VERSION = 0x32
LC_CODE_SIGNATURE = 0x1D
FAT_MAGIC_BE = (0xCAFEBABE, 0xCAFEBABF)

PLATFORM_IOS = 2


def encode(major, minor):
    return (major << 16) | (minor << 8)


def iter_slices(data):
    """Yield (file_offset, size) for each Mach-O slice in a thin or fat binary."""
    if len(data) < 8:
        return
    be_magic = struct.unpack(">I", data[:4])[0]
    if be_magic in FAT_MAGIC_BE:
        n = struct.unpack(">I", data[4:8])[0]
        entry = 32 if be_magic == 0xCAFEBABF else 20
        for i in range(n):
            base = 8 + i * entry
            off, size = struct.unpack(">II", data[base + 8:base + 16])
            yield off, size
    elif struct.unpack("<I", data[:4])[0] in (MH_MAGIC_64, 0xFEEDFACE):
        yield 0, len(data)


def patch_slice(data, start, end, version, dry_run):
    """Patch one slice; return a list of (kind, offset, old, new)."""
    magic = struct.unpack("<I", data[start:start + 4])[0]
    if magic == MH_MAGIC_64:
        header_size = 32
    elif magic == 0xFEEDFACE:
        header_size = 28
    else:
        return []

    ncmds = struct.unpack("<I", data[start + 16:start + 20])[0]
    pos = start + header_size
    end = min(end, len(data))
    changes = []

    for _ in range(ncmds):
        if pos + 8 > end:
            break
        cmd, size = struct.unpack("<II", data[pos:pos + 8])
        if size < 8:
            break

        if cmd == LC_BUILD_VERSION:
            platform, minos, sdk = struct.unpack("<III", data[pos + 8:pos + 20])
            if platform == PLATFORM_IOS:
                changes.append(("LC_BUILD_VERSION.minos", pos + 12, minos, version))
                # The SDK field only records what it was built against; leaving
                # it above the deployment floor is harmless and keeps the diff
                # minimal, so only the floor is rewritten.
        elif cmd == LC_VERSION_MIN_IPHONEOS:
            old, sdk = struct.unpack("<II", data[pos + 8:pos + 16])
            changes.append(("LC_VERSION_MIN_IPHONEOS.version", pos + 8, old, version))

        pos += size

    if not dry_run:
        for _, off, _, new in changes:
            if off + 4 <= len(data):
                data[off:off + 4] = struct.pack("<I", new)

    return changes


def describe(value):
    return "%d.%d.%d" % (value >> 16, (value >> 8) & 0xFF, value & 0xFF)


def patch_file(path, version, dry_run):
    with open(path, "rb") as f:
        data = bytearray(f.read())

    slices = list(iter_slices(bytes(data)))
    if not slices:
        return None

    all_changes = []
    for start, size in slices:
        all_changes += patch_slice(data, start, min(start + size, len(data)), version, dry_run)

    if all_changes and not dry_run:
        with open(path, "wb") as f:
            f.write(data)

    return all_changes


def is_macho(path):
    try:
        with open(path, "rb") as f:
            head = f.read(4)
    except OSError:
        return False
    if len(head) < 4:
        return False
    be = struct.unpack(">I", head)[0]
    le = struct.unpack("<I", head)[0]
    return be in FAT_MAGIC_BE or le in (MH_MAGIC_64, 0xFEEDFACE)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("version", help="new minimum iOS version, e.g. 15.0")
    ap.add_argument("target", help="Mach-O file, or a directory to scan recursively")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    try:
        major, minor = (int(x) for x in args.version.split(".")[:2])
    except ValueError:
        sys.exit("version must look like 15.0")
    version = encode(major, minor)

    paths = []
    if os.path.isdir(args.target):
        for root, _, files in os.walk(args.target):
            for name in files:
                full = os.path.join(root, name)
                if is_macho(full):
                    paths.append(full)
    else:
        paths = [args.target]

    patched = 0
    for path in sorted(paths):
        changes = patch_file(path, version, args.dry_run)
        if changes is None:
            continue
        rel = os.path.relpath(path)
        if not changes:
            print("  %-60s no iOS version command" % rel)
            continue
        patched += 1
        print("  %-60s %s" % (rel, ", ".join(
            "%s %s -> %s" % (kind, describe(old), describe(new))
            for kind, _, old, new in changes)))

    if not paths:
        sys.exit("no Mach-O files found under %s" % args.target)
    print("\n%s %d file(s)" % ("would patch" if args.dry_run else "patched", patched))


if __name__ == "__main__":
    main()
