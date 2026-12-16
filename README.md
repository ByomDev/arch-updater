# Actualizador de Arch

![Captura de la ventana principal](docs/screenshot.png)

Interfaz gráfica (PySide6/Qt6) para ver y aplicar actualizaciones en Arch Linux,
con cuatro pestañas —**Todo**, **Pacman**, **AUR** y **Revertir**— y una tabla con:

```
NOMBRE | PAGINA | VERSIÓN ACTUAL | VERSIÓN NUEVA | FUENTE | ESTADO
```

La interfaz es moderna y minimalista: tarjetas redondeadas, pestañas con
animación, estados vacíos y colores sincronizados en vivo con **Quickshell/Matugen**
(con respaldo para AGS) y con la paleta de **kitty**. Si no encuentra esos archivos,
usa un tema claro/oscuro automático según el sistema. La columna **PAGINA** está
oculta por defecto para dejar más espacio a los datos importantes; puedes mostrarla
desde *Menú (☰) → Mostrar columna de enlaces*.

El terminal vive en un panel inferior animado: cerrado solo muestra las
pestañas **Logs** y **Terminal**. Un clic en una pestaña despliega el panel
hasta justo debajo de la barra de búsqueda; otro clic en la pestaña activa lo
repliega. No hay botón adicional ni se abren ventanas externas.

No reimplementa el gestor de paquetes: consulta `pacman`, `checkupdates`, el
AUR y `yay`/`paru`, y lanza las órdenes correctas. Está pensada para Hyprland,
aunque funciona en cualquier entorno Wayland/X11.

## Características

- Actualizaciones de **repos oficiales** (core, extra, multilib) y de **AUR**.
- Versión instalada, versión nueva y **origen** (`core`, `extra`, `aur`…).
- Enlace a la página oficial del paquete (doble clic o menú contextual).
- Botón **Mantener** (🔒): el paquete no se actualiza hasta que lo liberes.
- Botón **Liberar** (🔓) para volver a permitirlo.
- **Revertir**: una pestaña propia que lista **todos** los paquetes instalados
  (`pacman -Q`) y, a la derecha, muestra la versión actual y las versiones
  anteriores disponibles en `/var/cache/pacman/pkg`, `~/.cache/yay/*/` y
  `~/.cache/paru/clone/*/`. Los paquetes con caché aparecen primero y el
  buscador principal (`Ctrl+F`) filtra tanto la lista como el detalle. Lanza
  `sudo pacman -U <paquete>` en el terminal embebido y, si la reversión
  funciona, ofrece añadir el paquete a la lista de excluidos.
- Actualización de repos siempre completa: `sudo pacman -Syu --ignore=…`.
- Actualización de AUR con `yay -Sua --ignore=…` o `paru -Sua --ignore=…`.
- **Terminal real (zsh) embebido** en la ventana: ahí aparecen los comandos, el
  prompt de contraseña de `sudo`, la salida de pacman/yay y las barras de
  progreso. No se abre ninguna terminal externa y también puedes escribir tus
  propios comandos.
- **Panel de terminal animado**: cerrado ocupa solo una barra inferior; al
  pulsar una pestaña se desliza hasta la barra de búsqueda y al volver a
  pulsarla se oculta. Las actualizaciones lo abren automáticamente para que
  veas el progreso y escribas la contraseña.
- **Colores integrados**: la interfaz lee el tema que Matugen genera para
  Quickshell (`~/.config/quickshell/config/colors.json`) —y mantiene respaldo
  para AGS— con recarga automática en vivo al cambiar de wallpaper. El terminal
  usa la paleta ANSI, el fondo, el cursor, la selección y la fuente de
  `~/.config/kitty/kitty.conf`.
- Diálogo con el comando exacto antes de ejecutar.
- Refresco automático al terminar la actualización.
- Interfaz con tarjetas redondeadas, pestañas animadas y barra de progreso.
- Tema de Quickshell/Matugen automático; si no existe, busca AGS o usa el
  claro/oscuro del sistema. Fuerza uno con `ARCH_UPDATER_THEME=dark` o
  `ARCH_UPDATER_THEME=light`.
- Atajos `Ctrl+1`, `Ctrl+2`, `Ctrl+3` y `Ctrl+4` para cambiar de pestaña.
- CLI completa y salida JSON para **Waybar**.
- Notificaciones de escritorio con `notify-send`.

## Por qué es seguro

- **Nunca** hace actualizaciones parciales de repos oficiales. Los paquetes en
  espera se excluyen con `--ignore`, no actualizando “solo algunos”.
- Las consultas no necesitan root y no bloquean la base de datos de pacman.
  `checkupdates` trabaja sobre una copia temporal.
- La interfaz no se ejecuta como root: la actualización se ejecuta en el
  terminal embebido y `sudo` pide la contraseña ahí mismo.
- El downgrade no descarga paquetes antiguos: solo usa los que ya están en las
  cachés locales y los instala con `sudo pacman -U` en el terminal embebido.
  Se descartan las firmas `.sig` y los paquetes de depuración `-debug-`.
- Los paquetes en espera se guardan en
  `~/.config/arch-updater/holds.json` y se pueden editar o borrar a mano.

## Requisitos

```bash
sudo pacman -S python pyside6 python-pyte pacman-contrib libnotify
# helper de AUR (elige uno)
sudo pacman -S yay        # o paru
```

- `pacman-contrib` aporta `checkupdates` (recomendado).
- `python-pyte` es el emulador de terminal que usa el panel inferior.
- Sin `checkupdates`, la app usa `pacman -Qu` y avisa de que puede estar
  desactualizado.
- Sin `yay`/`paru`, la pestaña AUR sigue mostrando actualizaciones en modo
  solo lectura.

## Instalación

### Opción A: script local (sin root, recomendado para probar)

```bash
cd arch-updater
./scripts/install-local.sh
```

Crea un venv en `~/.local/share/arch-updater/venv`, instala la app y deja
`~/.local/bin/arch-updater`. Asegúrate de tener `~/.local/bin` en `PATH`.

### Opción B: PKGBUILD

```bash
cd arch-updater
makepkg -si
```

El `PKGBUILD` incluido compila el proyecto que tienes delante. Para publicarlo
en AUR, cambia `source=()` por el tarball o repositorio oficial.

### Opción C: desarrollo

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/pip install PySide6-Essentials
.venv/bin/arch-updater --list
```

## Uso

```bash
arch-updater              # interfaz gráfica
arch-updater --list       # tabla en la terminal
```

### CLI

```bash
arch-updater --list
arch-updater --check-only          # 0 = sin updates, 1 = hay updates, 2 = error
arch-updater --notify              # notifica si hay actualizaciones
arch-updater --status-json         # JSON para Waybar
arch-updater --status-json ~/estado.json   # además guarda el informe completo

arch-updater --hold firefox        # no actualizar firefox
arch-updater --unhold firefox      # volver a permitirlo

arch-updater --upgrade-repos --dry-run   # muestra el comando, no ejecuta
arch-updater --upgrade-repos             # sudo pacman -Syu --ignore=…
arch-updater --upgrade-aur               # yay -Sua --ignore=…
```

### Tema e interfaz

La app toma automáticamente los colores que Matugen genera para Quickshell
(`~/.config/quickshell/config/colors.json`) y recarga la ventana en vivo en
cuanto Matugen actualiza el archivo al cambiar de wallpaper. El terminal usa
además la paleta ANSI, el fondo, el cursor y la fuente de kitty. No ejecuta el
shell ni añade widgets extra: solo lee los archivos de configuración.

Si no existe el tema de Quickshell, busca el de AGS como respaldo y, si tampoco
existe, usa el esquema claro/oscuro del sistema. Para forzar uno de los temas
integrados:

```bash
ARCH_UPDATER_THEME=dark arch-updater
ARCH_UPDATER_THEME=light arch-updater
```

Rutas alternativas (útil si tu configuración no está en `~/.config`):

```bash
ARCH_UPDATER_QUICKSHELL_CONFIG=~/ruta/colors.json arch-updater
ARCH_UPDATER_AGS_CONFIG=~/ruta/_variables.scss arch-updater
ARCH_UPDATER_KITTY_CONF=~/ruta/kitty.conf arch-updater
ARCH_UPDATER_NO_QUICKSHELL=1 arch-updater   # ignora Quickshell
ARCH_UPDATER_NO_SHELL_THEME=1 arch-updater  # ignora Quickshell/AGS y usa el tema del sistema
```

Atajos principales: `Ctrl+1/2/3/4` cambia de pestaña, `F5` refresca,
`Ctrl+F` busca, `Ctrl+H` mantiene los paquetes seleccionados y `Ctrl+Shift+H`
los libera. `Ctrl+Shift+D` abre la pestaña **Revertir** y `Ctrl+Shift+T`
reinicia el terminal y lo abre.

![Terminal expandido hasta la barra de búsqueda](docs/screenshot-terminal.png)

## Paquetes en espera

“Mantener” guarda el paquete en `~/.config/arch-updater/holds.json` y añade su
nombre al flag `--ignore` de la siguiente actualización. El paquete sigue
apareciendo en la tabla, atenuado y con estado **EN ESPERA**, para que no se te
olvide. “Liberar” lo quita y volverá a actualizarse en la siguiente pasada.

También puedes editar el fichero a mano:

```json
{
  "version": 1,
  "holds": ["firefox", "linux"]
}
```

## Revertir a versiones anteriores

La cuarta pestaña, **Revertir**, lista todos los paquetes instalados y marca
cuáles tienen versiones anteriores en la caché local. También puedes abrirla
con `Ctrl+4`, con el botón de deshacer de la cabecera, desde
*Menú ☰ → Paquetes → Revertir a versiones anteriores…* (`Ctrl+Shift+D`) o desde
el menú contextual de un paquete; en este último caso se selecciona ese paquete
automáticamente.

La búsqueda lee los paquetes `.pkg.tar.zst` de estas ubicaciones:

- `/var/cache/pacman/pkg/`
- `~/.cache/yay/*/`
- `~/.cache/paru/clone/*/`

Se ignoran las firmas `.sig` y los paquetes de depuración (`-debug-`). Después
compara cada archivo con `pacman -Q` y muestra **todos** los paquetes
instalados, tengan o no versiones anteriores. El orden prioriza los que sí las
tienen y, dentro de cada grupo, ordena alfabéticamente. El panel derecho muestra
la versión instalada y la lista de versiones anteriores, de más reciente a más
antigua, con su origen (`pacman`, `yay` o `paru`), arquitectura, tamaño y fecha.

Los colores distinguen las versiones de un vistazo:

- En **Todo**, **Pacman** y **AUR**: versión actual en rojo (`#f07178`) y
  versión nueva en verde (`#7ed491`).
- En **Revertir**: versión instalada en verde (`#7ed491`) y versión anterior en
  amarillo (`#e6b450`). Los paquetes sin caché se muestran en gris.

Al elegir un paquete y una versión y pulsar **Revertir a esta versión**, la app
pide confirmación y ejecuta `sudo pacman -U <ruta>` en el terminal embebido,
igual que el actualizador. El código de salida se guarda en
`~/.cache/arch-updater/…rc` para detectar el final del proceso.

Si el downgrade termina correctamente, la app ofrece añadir ese paquete a la
lista de excluidos (`holds.json`), que es la misma que alimenta el flag
`--ignore=` de `pacman -Syu` y de `yay -Sua`. Así no se actualizará por
accidente en la siguiente pasada.

## Hyprland

### Atajo y arranque

```ini
# ~/.config/hypr/hyprland.conf
bind = SUPER, U, exec, ~/.local/bin/arch-updater
windowrulev2 = float, class:^(arch-updater)$
windowrulev2 = center, class:^(arch-updater)$
windowrulev2 = size 1240 780, class:^(arch-updater)$
exec-once = arch-updater --notify
```

Si usas la configuración en **Lua** (`hyprland.lua`):

```lua
hl.bind("SUPER + U", hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/arch-updater"))

hl.window_rule({
    name = "arch-updater-float",
    match = { class = "^arch-updater$" },
    float = true,
    center = true,
    size = "1240 780",
})
```

`arch-updater` debe estar en el `PATH`. Si no lo está, usa la ruta completa
(`~/.local/bin/arch-updater`) o añade `~/.local/bin` al `PATH` en tu shell.

### Waybar

```jsonc
"custom/arch-updater": {
  "exec": "arch-updater --status-json",
  "return-type": "json",
  "interval": 1800,
  "format": "{}",
  "tooltip": true,
  "on-click": "arch-updater",
  "on-click-right": "arch-updater --list"
}
```

El JSON incluye `text`, `tooltip`, `class` (`has-updates` / `up-to-date`) y los
contadores `total`, `repo`, `aur`, `held`.

### Notificaciones

`--notify` usa `notify-send`, así que funciona con `mako`, `dunst` o `swaync`.
El comando `exec-once = arch-updater --notify` avisa al iniciar sesión.

## Cómo obtiene los datos

| Dato | Fuente |
|---|---|
| Updates de repos oficiales | `checkupdates` (o `pacman -Qu`) |
| Versión instalada | `pacman -Q` |
| Repo, URL, descripción | `/var/lib/pacman/sync/*.db` |
| Paquetes de AUR | `pacman -Qm` + `https://aur.archlinux.org/rpc/v5/info` |
| Paquetes de la pestaña Revertir | `pacman -Q` (todos los instalados) |
| Versiones anteriores | `/var/cache/pacman/pkg/` + `~/.cache/yay/*/` + `~/.cache/paru/clone/*/` (`.pkg.tar.zst`, sin `.sig` ni `-debug-`) |
| Comparación de versiones | `vercmp` (con fallback Python) |
| Actualización de repos | `pacman -Syu --ignore=…` (en el terminal embebido) |
| Actualización de AUR | `yay -Sua` / `paru -Sua` (en el terminal embebido) |
| Downgrade | `sudo pacman -U <paquete>` (en el terminal embebido) |

## Solución de problemas

- **“checkupdates no está instalado”**: `sudo pacman -S pacman-contrib`.
- **No aparece PySide6**: `sudo pacman -S pyside6` o usa `scripts/install-local.sh`.
- **El panel inferior dice que falta python-pyte**: `sudo pacman -S python-pyte`.
  Sin él, la app vuelve a abrir una terminal externa para actualizar.
- **No pide la contraseña**: la petición de `sudo` aparece dentro del terminal
  embebido; escribe la contraseña ahí. No hace falta polkit.
- **El terminal se ha cerrado**: pulsa `Ctrl+Shift+T` o usa
  *Menú (☰) → Ver → Reiniciar terminal*.
- **El terminal no usa los colores de kitty**: revisa
  `~/.config/kitty/kitty.conf`. También puedes indicar otra ruta con
  `ARCH_UPDATER_KITTY_CONF=/ruta/kitty.conf`; para el tema de Quickshell usa
  `ARCH_UPDATER_QUICKSHELL_CONFIG=/ruta/colors.json`.
- **Un paquete de AUR no aparece**: puede que no esté publicado en el AUR o que
  `pacman -Qm` no lo detecte. Revisa `pacman -Qm`.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

El test de interfaz usa el plugin `offscreen` de Qt, así que no necesita
pantalla.

## Estructura

```
src/archupdater/
├── __main__.py          # CLI y entrada principal
├── models.py            # UpdateItem
├── version.py           # vercmp con fallback
├── services/
│   ├── repo.py          # repos oficiales
│   ├── aur.py           # AUR RPC
│   ├── sync_db.py       # lectura de /var/lib/pacman/sync
│   ├── holds.py         # holds.json
│   ├── downgrade.py     # caché local y versiones anteriores
│   ├── upgrade.py       # comandos + marcador de fin
│   ├── status.py        # estado y Waybar
│   └── checker.py       # agregador
└── ui/
    ├── app.py           # QApplication
    ├── main_window.py   # ventana principal
    ├── downgrade_dialog.py # panel y diálogo de reversión desde la caché
    ├── theme.py         # tema Quickshell/Matugen + recarga en vivo + QSS
    ├── terminal_palette.py  # colores y fuente de kitty
    ├── widgets.py       # pestañas, logo, estados vacíos y cajón del terminal
    ├── terminal.py      # terminal embebido (PTY + pyte)
    └── table_model.py   # modelo + proxy
```

## Licencia

GPL-3.0-or-later.
