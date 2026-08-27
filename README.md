# UxPlay GUI

Desktop front end for the [UxPlay](https://github.com/FDH2/UxPlay) AirPlay mirroring server. It writes a config file and supervises one process — a launcher with a preferences form, not a reimplementation of the server.

> **UxPlay upstream** is FDH2/UxPlay (the maintained fork). This GUI is a thin wrapper around the system `uxplay` binary and its GStreamer plugin set.

![Simple page — start/stop, six core options, status, and log](data/screenshots/simple.png)
*Simple page — the only page most users need. The Advanced page's raw-options box (below) is the documented answer to “please add option X.”*

---

## Features

- **Simple page:** server name, PIN, video/audio sink, fixed network port, start/stop, status dot, PIN display, and log pane (2,000-line cap).
- **Advanced page:** auto-generated from `uxplay -h` — five groups plus **Uncategorized**, where any future option lands with upstream's help text as tooltip on day one, before the group map is updated.
- **Raw-options box** (bottom of Advanced): verbatim lines appended to the generated config. *This is why the GUI never needs 100% option coverage.*
- **Allow / Block** buttons appear when UxPlay reports a `deviceID`, writing `allow <id>` / `block <id>` for you.
- **Three-state firewall helper:** contiguous range → `allow 35000:35002`, non-contiguous bare `-p` → six discrete `allow <n>/tcp+udp` lines, no ports line → generic hint; always appends `5353/udp` for mDNS (`224.0.0.251` / `ff02::fb`).
- **mDNS detection:** read-only probe for `avahi-daemon` vs `systemd-resolved`, with a copy-pasteable command.
- **Session-aware video sink ranking:** `waylandsink` on Wayland, `xvimagesink` on X11, `glimagesink` on an XWayland fallback; probed via `gst-inspect-1.0`.

---

## Requirements

| Need | Package | Why |
|------|---------|-----|
| UxPlay ≥ 1:1.72.1 | `uxplay` | hard floor — `-rc` was added in 1.72.1; the PKGBUILD enforces `uxplay>=1:1.72.1` with epoch |
| Qt 6 + Python bindings | `pyside6` → `qt6-base` | GUI toolkit (LGPL, unlike PyQt6's GPL3-or-commercial) |
| GStreamer | `gstreamer` | owns `/usr/bin/gst-inspect-1.0` (probed, not hardcoded) |
| Line buffering | `coreutils` | provides `stdbuf -oL` — UxPlay's stdout is block-buffered through a pipe (PLAN §0.1) |
| Icons | `hicolor-icon-theme` | freedesktop icon theme |
| Native Wayland | `qt6-wayland` | promoted to `depends` so Wayland sessions don't silently fall back to XWayland |

Optional but useful:

- `gst-plugins-base-libs` — `xvimagesink` / `ximagesink` (X11)
- `gst-plugins-bad-libs` — `waylandsink` (native Wayland; default on Wayland)
- `gst-plugins-good`, `gst-plugin-gtk4`, `gst-plugin-va` — extra sinks, `gtk4paintablesink`, VA-API
- `avahi` (or `systemd-resolved` with `MulticastDNS=yes`) — mDNS so iPhone finds the server
- Theming on GNOME/XFCE/Hyprland — see next section

Python ≥ 3.14 (per `pyproject.toml`). Arch's Python is externally managed — use `uv` (see Build).

---

## Four-desktop notes

All four targets are **verified, not assumed**. The generic branch (any other `XDG_CURRENT_DESKTOP`) does nothing special and is a first-class path.

### KDE Plasma — zero config

Plasma sets `XDG_CURRENT_DESKTOP=KDE` and ships `KDEPlatformTheme`. Qt picks **Breeze** automatically — `QT_QPA_PLATFORMTHEME` is *unset* on a default Plasma Wayland session yet `QIcon.themeName()` already resolves to `breeze-dark`. Just install and run; light/dark, icon theme, and font follow the system.

Never rely on `QT_QPA_PLATFORMTHEME` to detect an active platform theme — test `QIcon.themeName() != ""` *after* constructing `QApplication` (PLAN §1.4).

### GNOME

GNOME typically has no Qt platform theme out of the box, so `QIcon.fromTheme` returns null and `QStyleHints.colorScheme()` is `Unknown`. Two fixes, both one line:

```bash
# GTK3 platform theme — libqgtk3.so already ships inside qt6-base, nothing extra to install
QT_QPA_PLATFORMTHEME=gtk3 uxplay-gui
```

This was measured to deliver themed icons *and* the correct dark/light palette on GNOME, XFCE, and Hyprland without `qt6ct` (PLAN §1.3). Put it in `~/.config/environment.d/99-qt.conf` or your session's autostart if you like it:

```ini
# ~/.config/environment.d/99-qt.conf
QT_QPA_PLATFORMTHEME=gtk3
```

Alternative: `qt6ct` (`pacman -S qt6ct`, then `QT_QPA_PLATFORMTHEME=qt6ct`) for a configurable style. Don't set both.

Without either, the app still runs — it falls back to `QStyle.standardIcon` and derives dark/light from the `QPalette.Window` luminance — but it will look foreign.

### XFCE

Same as GNOME: no native Qt platform theme. `QT_QPA_PLATFORMTHEME=gtk3` is the zero-extra-package fix; `qt6ct` if you want knobs.

### Hyprland / wlroots

`XDG_CURRENT_DESKTOP=Hyprland`. Native Wayland is automatic when `qt6-wayland` is installed; without it Qt falls back to **XWayland** (`platformName() == "xcb"` on a `wayland` session) and shows a diagnostic in About. Honour a user's `QT_QPA_PLATFORM=xcb` if set — it's often intentional.

**Video window tiling:** UxPlay's GStreamer video window is a *separate* Wayland toplevel. Hyprland tiles it. To float it, add a window rule (the GUI shows this as a dismissible hint with a Copy button):

```ini
# ~/.config/hypr/hyprland.conf
windowrulev2 = float, class:^(uxplay)$
# confirm the class with: hyprctl clients | grep -i uxplay
```

The GUI never writes to `hyprland.conf` — it only shows the information.

**Decorations:** wlroots compositors do draw decorations via `xdg-decoration`; some minimal setups disable them. The window is built to survive with none (status text is in-window, minimum size `560×520`, shortcuts `Ctrl+W`/`Ctrl+Q`).

**Tray:** there is no tray in the compositor itself. `waybar` with the `tray` module (or `ags`/`eww` equivalents) hosts it. The GUI's tray is strictly opt-in and never the primary surface: `QSystemTrayIcon.isSystemTrayAvailable()` is checked at startup; closing the window quits unless “Keep running in the tray when closed” is ticked, and then `setQuitOnLastWindowClosed(False)` applies. Without a host, the checkbox still appears but does nothing — “restart the app” after starting a bar is documented rather than hot-reloaded.

**HiDPI / fractional scale:** Qt 6 handles it; the icon is a single SVG at `hicolor/scalable/apps` so 125%/150% stays crisp. On XWayland fractional factors blur — that's an XWayland limitation, flagged by the diagnostic above.

**Dark / light:** KDE/GNOME-with-theme/`qt6ct` feed the palette automatically. When `colorScheme()` is `Unknown`, the status dot derives dark/light from the `QPalette.Window` luminance (`< 128`).

---

## Networking: firewall and mDNS

The GUI **never runs `sudo`, never touches a firewall, never starts/stops a daemon**. It only detects and shows a copy-pasteable command — this is load-bearing for a solo-maintained AUR package (SPEC §1.2).

### Firewall — which ports

UxPlay uses TCP+UDP `35000 35001 35002` by default (`-p 35000`). Bare `-p` means six non-contiguous legacy ports (`UDP 7011 6001 6000 TCP 7100 7000 7001`) — the helper then emits six discrete lines rather than a single range (PLAN §1.1). Always also allow **mDNS 5353/udp** (multicast `224.0.0.251` / `ff02::fb`; without it, the server starts but never appears on the iPhone).

The helper has three states:

| Condition | What the command shows |
|-----------|------------------------|
| Ports line parsed, contiguous | exact range from that line |
| Ports line parsed, non-contiguous (bare `-p`) | six `allow <n>/tcp+udp` lines |
| No ports line seen (default config) | generic `35000:35002` plus hint: tick **Fixed network port** for exact commands |

**UFW** (most common on Arch):

```bash
# contiguous (most users)
sudo ufw allow 35000:35002/tcp
sudo ufw allow 35000:35002/udp
sudo ufw allow 5353/udp

# bare -p (legacy discrete)
sudo ufw allow 7011/udp; sudo ufw allow 6001/udp; sudo ufw allow 6000/udp
sudo ufw allow 7100/tcp; sudo ufw allow 7000/tcp; sudo ufw allow 7001/tcp
sudo ufw allow 5353/udp
```

**firewalld:**

```bash
sudo firewall-cmd --permanent --add-port=35000-35002/tcp
sudo firewall-cmd --permanent --add-port=35000-35002/udp
sudo firewall-cmd --permanent --add-service=mdns   # opens 5353/udp
sudo firewall-cmd --reload
```

**nft:**

```bash
sudo nft add rule inet filter input tcp dport 35000-35002 accept
sudo nft add rule inet filter input udp dport 35000-35002 accept
sudo nft add rule inet filter input udp dport 5353 accept
```

If `Initialized server socket(s)` never appears, the firewall is the second thing to check after UxPlay being installed at all — the first “it doesn't work” cause after firewall is still “another UxPlay holds the ports.” Use the Diagnostics check below.

### mDNS — Avahi vs systemd-resolved

On Arch only **one** of these can own UDP 5353.

- **Avahi** (`avahi-daemon`): `busctl --system list | grep org.freedesktop.Avahi` or `systemctl is-active avahi-daemon`.
- **systemd-resolved**: `org.freedesktop.resolve1` on the bus, `systemctl is-active systemd-resolved`, and per-link `MulticastDNS=yes` (`resolvectl status`).

```bash
# Avahi (recommended for UxPlay)
sudo pacman -S avahi
sudo systemctl enable --now avahi-daemon
sudo ufw allow 5353/udp   # firewalld: --add-service=mdns
```

If both are enabled, disable one. The GUI's mDNS line reports which backend is active and degrades to `unknown` when `busctl`/`systemctl` are absent.

### “Where did my video window go” (Wayland)

The GUI and the GStreamer video window are **two separate Wayland toplevels**. On GNOME an app cannot raise its own other window, so the video may open on a different workspace/output. This is not a bug — document it rather than try to reparent the sink (SPEC §2.6).

---

## The raw-options box — “please add option X”

At the bottom of the **Advanced** page is a plain text box labelled *Extra options (one per line, no leading dash)*:

![Advanced page — auto-generated groups plus the raw-options box](data/screenshots/advanced.png)
*Every generated widget is already a thin wrapper around the same rc-file line this box writes by hand. If `-foo` is missing or mis-rendered, add `foo <value>` here — it is appended verbatim after every flag-driven line, via `rcfile.render(..., raw_lines)`, with no validation beyond a warning for a leading `-`, an indented `#`, or an unknown first token.*

This is why the GUI never needs 100% option coverage and why **feature requests for options are a documented non-issue**: adding `-foo` to the group map later is a one-line cosmetic fix, not a functional one. Upstream's option growth is purely additive — zero removals across ten tags (v1.66 → HEAD, 41 → 63 options), with tombstones left when something is removed — so a `dict` that round-trips is unnecessary; the file is a **pure output artifact** regenerated whole from `QSettings` on every save (PLAN §1.6), and `rcfile.read()` is only for the one-shot import of a pre-existing `~/.uxplayrc`.

If you're unsure which flag to paste, run `uxplay -h` — the first line after `Options:` is the flag, and the GUI's tooltip for every other widget is that flag's help text verbatim.

---

## Diagnostics

Run without a window for bug reports (values for `pw`/`pin`/`m`/`allow`/`block`/`key`/`reg` are redacted to `<redacted>` before printing, per PLAN §2.3):

```bash
uxplay-gui --diagnostics
```

Output includes: UxPlay version and binary found (`uxplay` / `stdbuf`), Qt/PySide version, `XDG_SESSION_TYPE` / `XDG_CURRENT_DESKTOP` / `WAYLAND_DISPLAY` / `DISPLAY` / `QT_QPA_PLATFORM`, `platformName()` (notably `xcb` on a `wayland` session → XWayland fallback), tray availability, probed sink lists, session-aware default sink, and the **redacted** effective rc file.

**Always do this first** when something fails:

```bash
stdbuf -oL uxplay -vs 0 -as 0
```

(`-vs 0` avoids opening a video window; wrap in `timeout 5 ...` so nothing is left running.) If it fails the same way there, the bug is in UxPlay, its GStreamer plugins, the firewall/mDNS, or the network — not in this GUI.

---

## Options: additive growth by design

UxPlay's option set only grows. Diffing `grep -oP 'arg\s*==\s*"\K-[a-zA-Z0-9]+' UxPlay-upstream/uxplay.cpp | sort -u` across `v1.66 → HEAD` shows **no removals**; when upstream does remove something it leaves a tombstone branch that prints an explanatory `exit(1)` rather than silently changing behaviour. The GUI therefore **parses `uxplay -h` at runtime** instead of hardcoding, and a new option appears automatically under **Uncategorized** with upstream's help text — no update needed. The only per-option data the project maintains is a flag→group dict (~40 entries) and a `TYPE_HINTS` dict for the six Simple-page flags — a new flag's group placement is a cosmetic fix, not a functional one.

The rc-file writer follows PLAN §1.5's contract exactly (byte `' '` only, `#` only at column 0, no unescaping, reject non-ASCII whitespace, `Arity.REQUIRED + value == ""` → omit the line).

---

## Non-goals (declare early, stay out of scope)

- **Firewall/mDNS control** — detection only, copy-paste commands.
- **Embedded video surface** — UxPlay owns the GStreamer window.
- **Profiles / cloud sync / import-export beyond the rc file** — the rc file *is* the export format.
- **Structured editors** for `-hls`, `-vrtp`, `-artp`, `-mp4`, `-vdmp`, `-admp` — free-form pipeline fragments belong in the raw box.
- **Windows/macOS** — untestable here.
- **Flatpak** — would need to ship UxPlay + plugins + Avahi/D-Bus; omitted by design.
- **Feature requests for options** — use the raw box (see above).

Supported platforms are **Arch / Arch-derived on KDE, GNOME, XFCE, Hyprland**. Other distributions/desktops are welcome, best-effort, unprioritized.

Response cadence: issues are read **monthly** (see issue template). This is a side project — the code maintenance is ~10 h/yr *because* the support policy caps the unbounded half.

---

## Build and test

Arch's Python is externally managed — all dev deps go through `uv` (`pip install` into the system interpreter will fail):

```bash
uv run pytest                                    # full suite (365 tests)
uv run pytest tests/test_rcfile.py::test_name    # single test
uv run pytest -m "not integration"               # skip tests needing the uxplay binary
QT_QPA_PLATFORM=offscreen uv run pytest          # headless, required in CI and used by default here
uv run ruff check src tests                      # lint
uv run mypy src                                  # types
uv run python -m uxplay_gui                      # run the app
uv run python -m uxplay_gui --diagnostics        # environment dump, redacted, no window

# Packaging checks (run after building data/*)
appstreamcli validate data/*.metainfo.xml
appstreamcli validate --pedantic data/*.metainfo.xml
desktop-file-validate data/*.desktop
bash -n PKGBUILD
```

Interesting checks against the real thing (always wrap `uxplay` in `timeout` and `-vs 0`):

```bash
uxplay -h
grep -oP 'arg\s*==\s*"\K-[a-zA-Z0-9]+' UxPlay-upstream/uxplay.cpp | sort -u
gst-inspect-1.0
timeout 5 stdbuf -oL uxplay -vs 0 -as 0
```

Building the AUR package locally:

```bash
makepkg -si                # builds uxplay-gui-0.1.0-1-any.pkg.tar.zst
makepkg --printsrcinfo > .SRCINFO   # AUR submission helper
namcap PKGBUILD            # when namcap is installed
namcap uxplay-gui-*.pkg.tar.zst
```

---

## License

LGPL-3.0-or-later. See the source headers and the PKGBUILD's `license` array. AppStream metadata is `CC0-1.0`.

## Support policy

- **If `stdbuf -oL uxplay -vs 0 -as 0` fails the same way**, close with a canned response pointing at `FDH2/UxPlay` — the GUI delegates lifecycle to that binary.
- Networking, GStreamer plugin availability, iOS behaviour, router/VLAN/WiFi isolation — out of scope, point at the README's Networking section.
- Only Arch + the four desktops are supported; other reports stay open but unprioritized.

`--diagnostics` output is mandatory in every bug report (the issue template enforces it).
