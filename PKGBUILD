# Maintainer: Safwan Usaid Lubdhak <lubdhak98@gmail.com>
# Upstream URL is the published repository; before the first public push it
# is a placeholder that tracks pyproject.toml's project name (uxplay-gui).
# Update `url` and `source` if the GitHub owner changes.
pkgname=uxplay-gui
pkgver=0.2.0
pkgrel=1
pkgdesc="Desktop front end for the UxPlay AirPlay mirroring server"
arch=('any')
# Pure-Python wheel (hatchling) — arch any is correct, but the wheel
# installs into /usr/lib/python3.X/site-packages, so a Python minor bump
# (e.g. 3.14 -> 3.15) is a forced rebuild, not a no-op. See PLAN.md §1.11.
url="https://github.com/anomalyco/uxplay-gui"
license=('LGPL-3.0-or-later')
depends=(
  'pyside6'
  'uxplay>=1:1.72.1'
  'gstreamer'
  'coreutils'
  'hicolor-icon-theme'
  'qt6-wayland'
)
makedepends=(
  'python-build'
  'python-installer'
  'python-hatchling'
)
optdepends=(
  'gst-plugins-base-libs: xvimagesink and ximagesink for X11 sessions'
  'gst-plugins-bad-libs: waylandsink for native Wayland (recommended for KDE/GNOME/Hyprland Wayland)'
  'gst-plugins-good: additional GStreamer sinks and filters'
  'gst-plugin-gtk4: gtk4paintablesink alternative video sink'
  'gst-plugin-va: VA-API decoder (vaapih264dec) and sink'
  'avahi: mDNS discovery so iPhone/iPad can find the server (or systemd-resolved with MulticastDNS=yes)'
  'qt6ct: theming on GNOME/XFCE/Hyprland (alternative: QT_QPA_PLATFORMTHEME=gtk3, see README)'
)
source=("$pkgname-$pkgver.tar.gz::https://github.com/anomalyco/$pkgname/archive/v$pkgver.tar.gz")
sha256sums=('SKIP')

build() {
  if [[ -d "$srcdir/$pkgname-$pkgver" ]]; then
    cd "$srcdir/$pkgname-$pkgver"
  else
    cd "$startdir"
  fi
  python -m build --wheel --no-isolation
}

package() {
  if [[ -d "$srcdir/$pkgname-$pkgver" ]]; then
    cd "$srcdir/$pkgname-$pkgver"
  else
    cd "$startdir"
  fi
  python -m installer --destdir="$pkgdir" dist/*.whl
  install -Dm644 data/uxplay-gui.desktop "$pkgdir/usr/share/applications/uxplay-gui.desktop"
  install -Dm644 data/uxplay-gui.svg "$pkgdir/usr/share/icons/hicolor/scalable/apps/uxplay-gui.svg"
  install -Dm644 data/uxplay-gui.metainfo.xml "$pkgdir/usr/share/metainfo/io.github.anomalyco.uxplay-gui.metainfo.xml"
  install -Dm644 README.md "$pkgdir/usr/share/doc/$pkgname/README.md"
}
# To regenerate .SRCINFO after bumping pkgver/pkgrel:
#   makepkg --printsrcinfo > .SRCINFO
