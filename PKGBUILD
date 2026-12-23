# Maintainer: Safwan Usaid Lubdhak <lubdhak98@gmail.com>
pkgname=uxplay-gui
pkgver=0.2.0
pkgrel=1
pkgdesc="Desktop front end for the UxPlay AirPlay mirroring server"
arch=('any')
# Pure-Python wheel (hatchling) — arch any is correct, but the wheel
# installs into /usr/lib/python3.X/site-packages, so a Python minor bump
# (e.g. 3.14 -> 3.15) is a forced rebuild, not a no-op. See PLAN.md §1.11.
url="https://github.com/lubdhak7414/uxplay-gui"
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
# Builds from this checkout. No release is tagged yet; add the tag's tarball to
# source=() once there is one.
source=()
sha256sums=()
# makepkg's default $srcdir is $startdir/src, which is this project's source
# tree: `makepkg -c` or `-C` would delete it. Build somewhere else.
if [[ ${BUILDDIR:-$startdir} -ef $startdir ]]; then
  BUILDDIR="$startdir/.makepkg"
fi

build() {
  cd "$startdir"
  rm -rf dist  # an older wheel would make `installer dist/*.whl` fail
  python -m build --wheel --no-isolation
}

package() {
  cd "$startdir"
  python -m installer --destdir="$pkgdir" dist/*.whl
  install -Dm644 data/uxplay-gui.desktop "$pkgdir/usr/share/applications/uxplay-gui.desktop"
  install -Dm644 data/uxplay-gui.svg "$pkgdir/usr/share/icons/hicolor/scalable/apps/uxplay-gui.svg"
  install -Dm644 data/uxplay-gui.metainfo.xml "$pkgdir/usr/share/metainfo/io.github.lubdhak7414.uxplay-gui.metainfo.xml"
  install -Dm644 README.md "$pkgdir/usr/share/doc/$pkgname/README.md"
}
# To regenerate .SRCINFO after bumping pkgver/pkgrel:
#   makepkg --printsrcinfo > .SRCINFO
