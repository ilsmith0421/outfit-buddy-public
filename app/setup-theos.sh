#!/usr/bin/env bash
# Sets up Theos on Linux (x86_64) for building the Outfit Buddy app: Theos itself, the
# L1ghtmann iOS toolchain (clang 11, ld64, ldid) and the iPhoneOS 12.4 SDK from
# theos/sdks. No Apple ID and no Xcode needed. Safe to run again: each step is
# skipped when it is already there.
#   bash app/setup-theos.sh            # installs into ~/theos
#   THEOS=/somewhere bash app/setup-theos.sh
set -euo pipefail

THEOS="${THEOS:-$HOME/theos}"
export THEOS
THEOS_COMMIT="8167f59de02fd32cf45b16bfcb1330dfa5c9974c" # tested 2026-12-11
TOOLCHAIN_URL="https://github.com/L1ghtmann/llvm-project/releases/download/test-210562a/iOSToolchain-x86_64.tar.xz"
TOOLCHAIN_SHA256="a72a7a577e2fbe2838b6b5e9c72034fa7d114af96f0e1d4b016f18730ce4056e"
SDK="iPhoneOS12.4"

for tool in git curl tar xz make perl zip fakeroot; do
	command -v "$tool" >/dev/null || { echo "missing: $tool (install it with your package manager)" >&2; exit 1; }
done

if [ ! -f "$THEOS/makefiles/common.mk" ]; then
	echo "==> Cloning Theos into $THEOS"
	git clone --recursive https://github.com/theos/theos.git "$THEOS"
	git -C "$THEOS" checkout -q "$THEOS_COMMIT"
	git -C "$THEOS" submodule update --init --recursive
else
	echo "==> Theos already in $THEOS ($(git -C "$THEOS" rev-parse --short HEAD))"
fi

if [ ! -x "$THEOS/toolchain/linux/iphone/bin/clang" ]; then
	echo "==> Downloading the iOS toolchain"
	tmp="$(mktemp -d)"
	curl -fL -o "$tmp/toolchain.tar.xz" "$TOOLCHAIN_URL"
	echo "$TOOLCHAIN_SHA256  $tmp/toolchain.tar.xz" | sha256sum -c -
	mkdir -p "$THEOS/toolchain"
	tar -xJf "$tmp/toolchain.tar.xz" -C "$THEOS/toolchain/"
	rm -f "$tmp/toolchain.tar.xz"
	rmdir "$tmp"
else
	echo "==> Toolchain already there"
fi
"$THEOS/toolchain/linux/iphone/bin/clang" --version | head -1

if [ ! -d "$THEOS/sdks/$SDK.sdk" ]; then
	echo "==> Downloading $SDK.sdk"
	"$THEOS/bin/install-sdk" "$SDK"
else
	echo "==> $SDK.sdk already there"
fi

echo "Theos is ready in $THEOS. Build: bash app/build.sh"
