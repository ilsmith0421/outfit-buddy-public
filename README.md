# Outfit Buddy

An iPhone app that picks your outfit from your own closet. Snap a photo of each piece. Claude tags it
(color, formality, warmth, cut, style...). Then pick a vibe (Casual, Work, Date night, Formal, or type your
own) and get three outfits that suit the vibe and today's weather.

- **Your closet stays at home.** Photos and data live on your own computer. The phone talks to it over your
  Wi-Fi, through HTTPS with a certificate that only your phone trusts.
- **No API key needed for the main features.** The computer runs [Claude Code](https://claude.com/claude-code)
  (`claude -p`) on your own Claude account to tag clothes and pick outfits.
- **Optional:** "See it worn" makes a picture of a mannequin wearing the outfit, with a Google Gemini API key
  (about 4¢ a picture).

**How to use the app:** [docs/HOW-TO-USE.md](docs/HOW-TO-USE.md).

```
iPhone app  --Wi-Fi, HTTPS-->  your computer: Caddy :8446 -> closet server (Python, SQLite, photos)
                                                              -> claude -p (tagging and picking)
                                                              -> Open-Meteo (weather, no key)
```

## What you need

- A computer that stays on at home: **Linux or macOS**. Python 3.9+, `openssl`, `curl`,
  [Caddy](https://caddyserver.com/docs/install) and [Claude Code](https://claude.com/claude-code), logged in
  (run `claude` once). A Claude subscription covers it.
- An iPhone on iOS 14 or newer, on the same Wi-Fi.
- A way to sideload the app (free Apple ID): [Sideloadly](https://sideloadly.io) (Windows/macOS),
  [AltStore](https://altstore.io), or [xtool](https://github.com/xtool-org/xtool) (Linux).

## 1. Set up the computer

```sh
git clone https://github.com/ilsmith0421/outfit-buddy-public.git
cd outfit-buddy-public
./setup.sh
```

`setup.sh` does the following:

- checks for the tools above and says what's missing
- makes a private certificate authority, plus an HTTPS certificate for this computer (`<name>.local`, plus
  its current IP)
- asks a few optional questions: your town (for the weather), your birth year and men's or women's style
- on Linux with systemd, installs and starts two background services that come back after a reboot
- prints the exact address and steps for the phone

On **macOS**, or Linux without systemd, start it with `./run.sh` and leave that window open.

You can run `./setup.sh` again at any time. Your closet and your certificate are kept. Run it again when your
computer's IP changes, and once a year to renew the certificate (it renews when under 30 days are left).

Your data lives in `~/.local/share/outfit-buddy` (closet.db, photos/, tls/). Back up that folder.

**Firewall:** if your computer has one, allow TCP ports **8446** (the app) and **8447** (the certificate
download) from your home network. `setup.sh` prints the lines for ufw. macOS asks the first time: click
Allow.

## 2. Trust the certificate on the iPhone (once)

1. On the iPhone, in **Safari**, open `http://<your computer's IP>:8447/outfit-buddy-ca.cer`. `setup.sh`
   prints the exact link. Tap **Allow**.
2. **Settings > General > VPN & Device Management > Outfit Buddy Home CA > Install**.
3. **Settings > General > About > Certificate Trust Settings**: turn on **Outfit Buddy Home CA**.

The certificate only lets your phone trust your own computer. It can't see your other traffic. You can
remove it any time in VPN & Device Management.

## 3. Install the app

Download `OutfitBuddy.ipa` from the [latest release](https://github.com/ilsmith0421/outfit-buddy-public/releases/latest),
then install it with your free Apple ID:

- **Sideloadly** (Windows/macOS): plug in the iPhone, drop the .ipa in, enter your Apple ID, Start.
- **AltStore**: My Apps > + > pick the .ipa. AltStore refreshes it for you.
- **xtool** (Linux): `xtool auth login` once, then `xtool install OutfitBuddy.ipa` with the phone plugged in.

Then, on the iPhone:

- **Settings > General > VPN & Device Management**: trust your Apple ID's developer profile.
- iOS 16 or newer: **Settings > Privacy & Security > Developer Mode** on (the phone restarts).

A free Apple ID's install lasts **7 days**. Install again (or let AltStore refresh it) before then. Your
closet is on the computer, so nothing is lost when it runs out.

Prefer to build it yourself? On Linux: `bash app/setup-theos.sh` once, then `bash app/build.sh`. The .ipa
is in `app/OutfitBuddy/packages/`.

## 4. Connect

Open Outfit Buddy. It says **Connect to your closet**. Tap **Server address** and type the address
`setup.sh` printed, like `my-pc.local:8446`. When iOS asks to find devices on your local network, tap
**Allow**. You can change the address later in Settings.

Next: [docs/HOW-TO-USE.md](docs/HOW-TO-USE.md).

## Optional: "See it worn" pictures

Get a key at [Google AI Studio](https://aistudio.google.com/apikey), then:

```sh
printf '%s\n' 'YOUR_KEY' > ~/.local/share/outfit-buddy/worn-picture.key
chmod 600 ~/.local/share/outfit-buddy/worn-picture.key
```

Without it, everything else works, and the See it worn button says the key is missing.

## Troubleshooting

| On the phone | Fix |
|---|---|
| Can't reach ... | Same Wi-Fi? Server running? (`systemctl --user status outfit-buddy outfit-buddy-caddy`, or `./run.sh` on macOS.) Firewall allows 8446? Try the IP address instead of `name.local`. Settings > Outfit Buddy > Local Network on? |
| That isn't your ... (certificate) | Do step 2 again, including the Certificate Trust Settings switch. If you used the IP, run `./setup.sh` again after the IP changes. |
| App won't open | Install expired (7 days): install it again. Developer Mode is on? |
| Picks or tags fail | On the computer, run `claude -p "say hi"` as the same user. If it asks you to log in, run `claude` and log in. |

Logs (Linux): `journalctl --user -u outfit-buddy -u outfit-buddy-caddy`. Check from the computer:
`curl --cacert ~/.local/share/outfit-buddy/tls/ca.crt https://$(hostname -s).local:8446/health`.

## For developers

- `server/`: the closet server (Python standard library only). API: [docs/API.md](docs/API.md).
- `app/`: the iPhone app (Objective-C, UIKit, Theos). See [app/README.md](app/README.md).
- Tests: `sh tests/run.sh`.
- Settings the server reads: `OUTFIT_BUDDY_CLAUDE` (path to `claude`), `OUTFIT_BUDDY_TAGGING=off`,
  `OUTFIT_BUDDY_IMAGE_KEY`. Setup reads `OUTFIT_BUDDY_HOST`, `OUTFIT_BUDDY_PORT` (8446),
  `OUTFIT_BUDDY_CA_PORT` (8447), `OUTFIT_BUDDY_SERVER_PORT` (8791) and `OUTFIT_BUDDY_DATA`.

The closet kinds are shirt, pants, shoes, jacket, belt and watch, so it fits a shirt-and-pants wardrobe best.

## License

MIT. See [LICENSE](LICENSE).
