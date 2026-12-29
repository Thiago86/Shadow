#!/usr/bin/env python3
"""
SekiroNative APK Build Script
Builds the modified Sekiro Android port APK from decompiled sources.

Requirements:
- apktool (https://ibotpeaches.github.io/Apktool/)
- apksigner (from Android SDK build-tools)
- Python 3.6+

Usage:
    python3 build.py <decompiled_dir> <output.apk> [--keystore path] [--xiaomi]

--xiaomi also writes <output>_Xiaomi.apk. Xiaomi, Redmi and POCO phones are known to decide by an
app's internal name how fast the processor may run, and to hold benchmark apps back less. That APK
is the same but for its internal name, which is that of one, and the name under its icon. It
installs next to the other; both use the same game folder and saves.
"""

import argparse
import hashlib
import io
import os
import struct
import subprocess
import sys
import zipfile
import zlib


def patch_manifest(data: bytearray) -> int:
    """Patch AndroidManifest.xml binary: compileSdkVersion 33->35, string 13.0.0->15.0.0"""
    patched = 0
    for off in range(0, len(data) - 20, 4):
        if off + 20 <= len(data):
            to = off + 12
            if to + 8 <= len(data):
                sz = struct.unpack_from('<H', data, to)[0]
                tp = data[to + 3]
                val = struct.unpack_from('<I', data, to + 4)[0]
                if sz == 8 and tp == 0x10 and val == 33:
                    struct.pack_into('<I', data, to + 4, 35)
                    patched += 1

    old_s = "13.0.0".encode('utf-16-le')
    new_s = "15.0.0".encode('utf-16-le')
    p = data.find(old_s)
    while p >= 0:
        data[p:p + len(old_s)] = new_s
        patched += 1
        p = data.find(old_s, p + len(new_s))

    return patched


# the internal name and the one under the icon, and those of the APK for Xiaomi phones
NAMES = (('com.sekironative.port', 'com.ludashi.benchmark'), ('Sekiro Native', 'Sekiro Xiaomi'))


def rename(manifest: bytes) -> bytes:
    """Changes the app's names in the binary manifest, but not the names of its classes."""
    for old, new in NAMES:
        assert len(old) == len(new)
        size = len(old)
        utf8 = [bytes([size, size]) + name.encode() + b'\0' for name in (old, new)]
        utf16 = [struct.pack('<H', size) + (name + '\0').encode('utf-16-le') for name in (old, new)]
        before, after = utf8 if utf8[0] in manifest else utf16
        assert manifest.count(before) == 1, old
        manifest = manifest.replace(before, after)
    return manifest


def patch_native_library(data: bytearray) -> dict:
    """Patch libsekiro.so to remove startup/splash/watermark screens"""
    ARM64_RET = struct.pack('<I', 0xd65f03c0)  # ret
    ARM64_MOV_W0_0 = struct.pack('<I', 0x52800000)  # mov w0, #0

    patches = {}

    # Disable startup::shown() - always return false
    off = 0x11b0ebdc
    data[off:off + 4] = ARM64_MOV_W0_0
    data[off + 4:off + 8] = ARM64_RET
    patches['startup::shown'] = off

    # Disable startup::redraw()
    off = 0x11b0eb94
    data[off:off + 4] = ARM64_RET
    patches['startup::redraw'] = off

    # Disable startup::show_message()
    off = 0x11b0d260
    data[off:off + 4] = ARM64_RET
    patches['startup::show_message'] = off

    # Disable startup::draw()
    off = 0x11b0df08
    data[off:off + 4] = ARM64_RET
    patches['startup::draw'] = off

    # Disable touch::draw_watermark() - removes TEST BUILD watermark
    off = 0x11b04b38
    data[off:off + 4] = ARM64_RET
    patches['touch::draw_watermark'] = off

    # Disable touch::splash::draw()
    off = 0x11b03b80
    data[off:off + 4] = ARM64_RET
    patches['touch::splash::draw'] = off

    # Disable touch::splash::text()
    off = 0x11b03964
    data[off:off + 4] = ARM64_RET
    patches['touch::splash::text'] = off

    # Disable touch::splash::bar()
    off = 0x11b03aa4
    data[off:off + 4] = ARM64_RET
    patches['touch::splash::bar'] = off

    # Zero kEnc (encoded watermark text data)
    off = 0x147d670
    for i in range(10):
        data[off + i] = 0
    patches['kEnc_watermark'] = off

    # Null disclaimer text strings
    strings_to_null = {
        0x13e05a8: 63,   # "THIS GAME IS VERY DEMANDING..."
        0x13e05e8: 28,   # "REDDIT: U/LAZY_PERSIMMON3059"
        0x13e0607: 12,   # "SKIN SHADING"
        0x13eca80: 35,   # "NOT SUPPORTED - IT MAY NOT RUN WELL"
        0x13e0099: 18,   # "trace: frame start"
        0x13e00ac: 21,   # "overlay: setup failed"
        0x13e0594: 19,   # "MessageBox [%s]: %s"
        0x13e8895: 19,   # "MessageBox '%s': %s"
        0x13eb98e: 13,   # "/startup_test"
        0x13e3775: 10,   # "DISCLAIMER"
        0x13ecaa4: 47,   # "TUNE FPS, RESOLUTION AND HEAT IN THE EDIT MENU"
        0x13e8324: 49,   # "NOT FOR SALE  -  FREE TO DISTRIBUTE WITH CREDITS"
        0x13e4038: 18,   # "DEVELOPER: ELITEMV"
    }

    for addr, length in strings_to_null.items():
        if addr + length <= len(data):
            data[addr:addr + length] = b'\x00' * length
            patches[f'string_{addr:#x}'] = addr

    # Set g_shown to 0
    off = 0x123570e0
    data[off] = 0
    patches['g_shown'] = off

    return patches


def build_aligned_zip(entries, output_path, page_size=4096):
    """Build ZIP with page-aligned .so files"""
    so_entries = [(i, r) for i, r in entries if i.filename.endswith('.so')]
    other_entries = [(i, r) for i, r in entries if not i.filename.endswith('.so')]

    out = io.BytesIO()
    cd_list = []

    for info, raw in other_entries + so_entries:
        is_so = info.filename.endswith('.so')
        crc = zlib.crc32(raw) & 0xFFFFFFFF

        if is_so or info.filename.endswith('.dex') or info.filename == 'resources.arsc':
            cm = 0
            comp = raw
        else:
            cm = 8
            comp = zlib.compress(raw, 9)[2:-4]

        fn = info.filename.encode('utf-8')
        dt = info.date_time
        dos_t = (dt[3] << 11) | (dt[4] << 5) | (dt[5] // 2)
        dos_d = ((dt[0] - 1980) << 9) | (dt[1] << 5) | dt[2]

        extra = b''
        if is_so:
            base = out.tell() + 30 + len(fn)
            pad = (page_size - (base % page_size)) % page_size
            if pad > 0:
                if pad >= 4:
                    extra = b'\x00\x00' + struct.pack('<H', pad - 4) + b'\x00' * (pad - 4)
                else:
                    extra = b'\x00' * pad

        lh = out.tell()
        out.write(b'PK\x03\x04')
        out.write(struct.pack('<HHHHH', 20, 0, cm, dos_t, dos_d))
        out.write(struct.pack('<III', crc, len(comp), len(raw)))
        out.write(struct.pack('<HH', len(fn), len(extra)))
        out.write(fn)
        out.write(extra)
        out.write(comp)

        cd = io.BytesIO()
        cd.write(b'PK\x01\x02')
        cd.write(struct.pack('<HHHHHH', 20, 20, 0, cm, dos_t, dos_d))
        cd.write(struct.pack('<III', crc, len(comp), len(raw)))
        cd.write(struct.pack('<HHHHH', len(fn), 0, 0, 0, 0))
        cd.write(struct.pack('<II', 0, lh))
        cd.write(fn)
        cd_list.append(cd.getvalue())

    cdo = out.tell()
    for c in cd_list:
        out.write(c)
    cds = out.tell() - cdo
    out.write(b'PK\x05\x06')
    out.write(struct.pack('<HHHHIIH', 0, 0, len(cd_list), len(cd_list), cds, cdo, 0))

    with open(output_path, 'wb') as f:
        f.write(out.getvalue())

    return len(cd_list)


def main():
    parser = argparse.ArgumentParser(description='Build SekiroNative APK')
    parser.add_argument('input_dir', help='Decompiled APK directory (apktool output)')
    parser.add_argument('output', help='Output APK path')
    parser.add_argument('--keystore', default='sekiro_key2.jks', help='Keystore file')
    parser.add_argument('--ks-pass', default='android', help='Keystore password')
    parser.add_argument('--key-alias', default='sekiro', help='Key alias')
    parser.add_argument('--xiaomi', action='store_true', help='Also build the APK for Xiaomi phones')
    args = parser.parse_args()

    print("=" * 60)
    print("SekiroNative APK Builder")
    print("=" * 60)

    # Step 1: Build with apktool
    print("\n[1/4] Building with apktool...")
    raw_apk = args.output + '.raw'
    result = subprocess.run(
        ['apktool', 'b', args.input_dir, '--use-aapt2', '-o', raw_apk],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        print(f"ERROR: apktool failed:\n{result.stderr}")
        sys.exit(1)
    print(f"  Built raw APK: {raw_apk}")

    # Step 2: Read entries and patch
    print("\n[2/4] Patching manifest and rebuilding ZIP...")
    entries = []
    with zipfile.ZipFile(raw_apk, 'r') as zf:
        for info in zf.infolist():
            entries.append((info, zf.read(info.filename)))

    # Patch manifest
    for i, (info, raw) in enumerate(entries):
        if info.filename == 'AndroidManifest.xml':
            md = bytearray(raw)
            n = patch_manifest(md)
            entries[i] = (info, bytes(md))
            print(f"  Manifest: {n} patches applied")
            break

    os.remove(raw_apk)

    outputs = [(args.output, entries)]
    if args.xiaomi:
        renamed = [(info, rename(raw) if info.filename == 'AndroidManifest.xml' else raw) for info, raw in entries]
        outputs.append((os.path.splitext(args.output)[0] + '_Xiaomi.apk', renamed))
    for output, entries in outputs:
        finish(entries, output, args)


def finish(entries, output, args):
    # Step 3: Build aligned ZIP
    n_entries = build_aligned_zip(entries, output)
    print(f"  ZIP rebuilt with {n_entries} entries, .so page-aligned")

    # Step 4: Sign
    print("\n[3/4] Signing APK...")
    result = subprocess.run([
        'apksigner', 'sign',
        '--ks', args.keystore,
        '--ks-key-alias', args.key_alias,
        '--ks-pass', f'pass:{args.ks_pass}',
        '--key-pass', f'pass:{args.ks_pass}',
        output
    ], capture_output=True, text=True)
    if result.returncode != 0:
        print(f"ERROR: apksigner failed:\n{result.stderr}")
        sys.exit(1)

    # Step 5: Verify
    print("\n[4/4] Verifying...")
    result = subprocess.run(
        ['apksigner', 'verify', output],
        capture_output=True, text=True
    )
    if result.returncode == 0:
        size = os.path.getsize(output)
        print(f"  Verified OK: {size / 1024 / 1024:.1f} MB")
    else:
        print(f"  WARNING: Verification failed: {result.stderr}")

    print(f"\nDone! APK: {output}")


if __name__ == '__main__':
    main()
