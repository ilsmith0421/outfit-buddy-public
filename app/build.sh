#!/usr/bin/env bash
# Builds the Outfit Buddy iPhone app into an .ipa with Theos (on Linux) and checks it. Prints the .ipa's path.
#   bash app/setup-theos.sh   # once: Theos, the iOS toolchain and the iPhoneOS 12.4 SDK in ~/theos
#   bash app/build.sh
# By default the app trusts the certificates installed on the phone (install the Outfit Buddy Home CA there,
# see the README). CA_CERT=<pem> (e.g. ~/.local/share/outfit-buddy/tls/ca.crt) builds that CA into the app
# instead, and then the app trusts only servers that chain to it.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
export THEOS="${THEOS:-$HOME/theos}"
if [ ! -x "$THEOS/toolchain/linux/iphone/bin/clang" ] || [ ! -d "$THEOS/sdks/iPhoneOS12.4.sdk" ]; then
	echo "Theos is not set up in $THEOS: run bash app/setup-theos.sh first" >&2
	exit 1
fi

cd "$here/OutfitBuddy"
rm -f Resources/home-ca.der
if [ -n "${CA_CERT:-}" ]; then
	openssl x509 -in "$CA_CERT" -outform der -out Resources/home-ca.der
	echo "Building in the CA from $CA_CERT" >&2
fi
make clean >/dev/null
make package FINALPACKAGE=1
ipa="$here/OutfitBuddy/packages/$(grep '^Package:' control | cut -d' ' -f2)_$(grep '^Version:' control | cut -d' ' -f2).ipa"
python3 -I "$here/check_ipa.py" "$ipa"
echo "$ipa"
