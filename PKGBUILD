# Maintainer: ByomDev
pkgname=arch-updater
pkgver=0.1.0
pkgrel=1
pkgdesc="Actualizador gráfico para Arch Linux (repos oficiales + AUR)"
arch=('any')
url="https://github.com/ByomDev/arch-updater"
license=('GPL-3.0-or-later')
depends=('python' 'pyside6' 'python-pyte' 'pacman-contrib' 'libnotify')
optdepends=(
    'yay: actualizar paquetes de AUR'
    'paru: alternativa a yay'
    'hyprpolkitagent: diálogo de autenticación en Hyprland'
)
makedepends=('python-build' 'python-installer' 'python-wheel' 'python-setuptools')
source=()
sha256sums=()

# Este PKGBUILD compila el proyecto que tienes delante (ejecútalo con
# `makepkg -si` dentro de la carpeta del proyecto). Para publicarlo en AUR,
# sustituye `source=()` por el tarball/git oficial y ajusta `build()`.
build() {
    cd "$startdir"
    python -m build --wheel --no-isolation
}

package() {
    cd "$startdir"
    python -m installer --destdir="$pkgdir" dist/*.whl
    install -Dm644 resources/arch-updater.desktop \
        "$pkgdir/usr/share/applications/arch-updater.desktop"
    install -Dm644 README.md "$pkgdir/usr/share/doc/$pkgname/README.md"
    install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
