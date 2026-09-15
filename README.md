# UxPlay GUI

Desktop front end for the [UxPlay](https://github.com/FDH2/UxPlay) AirPlay mirroring server. It writes a config file and supervises one process — a launcher with a preferences form, not a reimplementation of the server.

> **UxPlay upstream** is FDH2/UxPlay (the maintained fork). This GUI is a thin wrapper around the system `uxplay` binary and its GStreamer plugin set.

![UxPlay GUI — device name, PIN toggle, start/stop, and log; the Setup wizard runs on first launch](data/screenshots/simple.png)
*One window, one card. Everything UxPlay needs to start is here; a first-run Setup wizard (right) checks your port and firewall once and gets out of the way.*

---

## Features

- **One-card window:** device name, optional PIN, start/stop, status dot, and a log pane (2,000-line cap).
- **Setup wizard on first launch:** checks the port and detects your firewall (ufw/firewalld), shows the exact commands, and changes nothing on its own — you copy and run them.
- **Fixed or auto port**, set from the main window; the firewall commands shown adjust to match.
- **Three-state firewall helper under the hood:** contiguous range → `allow 35000:35002`, non-contiguous bare `-p` → six discrete `allow <n>/tcp+udp` lines, no ports line → generic hint; always appends `5353/udp` for mDNS (`224.0.0.251` / `ff02::fb`).
- **mDNS detection:** read-only probe for `avahi-daemon` vs `systemd-resolved`, with a copy-pasteable command.
- **Diagnostics command** (`uxplay-gui --diagnostics`) for bug reports — see below.

An earlier version of this GUI had a second, auto-generated "Advanced" page mirroring every `uxplay` flag plus a raw-options passthrough box. It worked, but for a one-click AirPlay launcher it was more surface area than the project needed, so it was cut in favor of the single card above — the code is still in `ui/advanced_page.py` and under test, just not wired into the app. If you need a flag beyond device name / PIN / port, run `uxplay` directly; everything the binary supports is available that way.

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

**Decorations:** wlroots compositors do draw decorations via `xdg-decoration`; some minimal setups disable them. The window is built to survive with none (status text is in-window, minimum size `520×640`, shortcuts `Ctrl+W`/`Ctrl+Q`).

**Tray:** the 0.2.0 simplification removed the tray integration along with the Advanced page — closing the window quits the app on every desktop, including Hyprland. The tray code (`ui/tray.py`) is still in the tree but unused.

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

## Diagnostics

Run without a window for bug reports (values for `pw`/`pin`/`m`/`allow`/`block`/`key`/`reg` are redacted to `<redacted>` before printing, per PLAN §2.3):

```bash
uxplay-gui --diagnostics
```

Output includes: `XDG_SESSION_TYPE` / `XDG_CURRENT_DESKTOP` / `QT_QPA_PLATFORM` / `QT_QPA_PLATFORMTHEME` / `WAYLAND_DISPLAY` / `DISPLAY`, Python version and platform, mDNS backend status, and the **redacted** effective rc file.

**Always do this first** when something fails:

```bash
stdbuf -oL uxplay -vs 0 -as 0
```

(`-vs 0` avoids opening a video window; wrap in `timeout 5 ...` so nothing is left running.) If it fails the same way there, the bug is in UxPlay, its GStreamer plugins, the firewall/mDNS, or the network — not in this GUI.

---

## Non-goals (declare early, stay out of scope)

- **Firewall/mDNS control** — detection only, copy-paste commands.
- **Embedded video surface** — UxPlay owns the GStreamer window.
- **Profiles / cloud sync / import-export beyond the rc file** — the rc file *is* the export format.
- **A settings page for every `uxplay` flag** — cut in the 0.2.0 simplification; see the note under Features.
- **Windows/macOS** — untestable here.
- **Flatpak** — would need to ship UxPlay + plugins + Avahi/D-Bus; omitted by design.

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
