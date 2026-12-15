#!/usr/bin/env python3
"""Checks the Outfit Buddy .ipa: one app in Payload/, an arm64 executable, an Info.plist with the
camera and photo library usage texts and MinimumOSVersion 14.0, a home CA as a DER certificate when one is built in (CA_CERT),
and the home screen icon: CFBundleIcons naming AppIcon60x60, whose PNGs (60@2x 120 px, 60@3x 180 px, and the
1024 px AppIcon1024.png) are in the app at their sizes.
    python3 -I app/check_ipa.py app/OutfitBuddy/packages/com.outfitbuddy.app_0.1.0.ipa
Exits 1 and says what is wrong when a check fails."""
import plistlib
import struct
import sys
import zipfile

MIN_OS = "14.0"
MACHO_64 = 0xFEEDFACF
CPU_TYPE_ARM64 = 0x0100000C
ICON_NAME = "AppIcon60x60"
ICON_FILES = {"AppIcon60x60@2x.png": 120, "AppIcon60x60@3x.png": 180, "AppIcon1024.png": 1024}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_COLOR_RGB = 2  # IHDR colour type: RGB, no alpha channel


def png_size(data):
    """(width, height) of a PNG from its IHDR chunk, or None when the data is not a PNG."""
    if len(data) < 24 or data[:8] != PNG_SIGNATURE or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def icon_problems(info, read, names):
    """What is wrong with the home screen icon: the CFBundleIcons keys and the PNG files they name."""
    problems = []
    icons = info.get("CFBundleIcons")
    primary = icons.get("CFBundlePrimaryIcon") if isinstance(icons, dict) else None
    files = primary.get("CFBundleIconFiles") if isinstance(primary, dict) else None
    if not isinstance(files, list) or ICON_NAME not in files:
        problems.append("CFBundleIcons > CFBundlePrimaryIcon > CFBundleIconFiles does not name %s" % ICON_NAME)
    for name, size in sorted(ICON_FILES.items()):
        if name not in names:
            problems.append("icon %s is missing" % name)
            continue
        data = read(name)
        got = png_size(data)
        if got is None:
            problems.append("icon %s is not a PNG" % name)
        elif got != (size, size):
            problems.append("icon %s is %dx%d, not %dx%d" % (name, got[0], got[1], size, size))
        elif data[25] != PNG_COLOR_RGB:
            problems.append("icon %s is not plain RGB (iOS wants icons with no alpha)" % name)
    return problems


def is_der_certificate(data):
    """A DER X.509 certificate is one SEQUENCE (0x30) whose length covers the file."""
    if len(data) < 4 or data[0] != 0x30:
        return False
    first = data[1]
    if first < 0x80:
        return 2 + first == len(data)
    count = first & 0x7F
    if count == 0 or count > 4 or len(data) < 2 + count:
        return False
    return 2 + count + int.from_bytes(data[2:2 + count], "big") == len(data)


def check(path):
    problems = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        apps = sorted({n.split("/")[1] for n in names if n.startswith("Payload/") and n.count("/") >= 2
                       and n.split("/")[1].endswith(".app")})
        if len(apps) != 1:
            return ["expected one .app in Payload/, found %r" % apps]
        app_dir = "Payload/%s/" % apps[0]
        info = plistlib.loads(z.read(app_dir + "Info.plist"))
        for key in ("NSCameraUsageDescription", "NSPhotoLibraryUsageDescription"):
            if not str(info.get(key, "")).strip():
                problems.append("%s is missing or empty" % key)
        if info.get("MinimumOSVersion") != MIN_OS:
            problems.append("MinimumOSVersion is %r, not %r" % (info.get("MinimumOSVersion"), MIN_OS))
        exe = app_dir + str(info.get("CFBundleExecutable"))
        if exe not in names:
            problems.append("executable %s is missing" % exe)
        else:
            head = z.read(exe)[:8]
            magic, cpu = struct.unpack("<II", head) if len(head) == 8 else (0, 0)
            if magic != MACHO_64 or cpu != CPU_TYPE_ARM64:
                problems.append("executable is not a 64-bit arm64 Mach-O")
        ca = app_dir + "home-ca.der"
        if ca not in names:
            pass  # no CA built in: the app uses the phone's trusted certificates
        elif not is_der_certificate(z.read(ca)):
            problems.append("home-ca.der is not a DER certificate")
        problems += icon_problems(info, lambda n: z.read(app_dir + n),
                                  {n[len(app_dir):] for n in names if n.startswith(app_dir)})
    return problems


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    problems = check(sys.argv[1])
    for p in problems:
        print("FAIL:", p, file=sys.stderr)
    if not problems:
        print("ok: %s" % sys.argv[1])
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
