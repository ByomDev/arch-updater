"""Modelo de tabla y proxy de filtrado para Qt."""

from __future__ import annotations

import re

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QBrush, QColor, QFont

from ..models import UpdateItem
from ..services.downgrade import CachedPackage, DowngradeCandidate

COLUMNS = ["NOMBRE", "PAGINA", "VERSIÓN ACTUAL", "VERSIÓN NUEVA", "FUENTE", "ESTADO"]
DOWNGRADE_COLUMNS = ["PAQUETE", "INSTALADA", "VERSIONES"]
VERSION_COLUMNS = ["VERSIÓN", "ARQUITECTURA", "ORIGEN", "TAMAÑO", "FECHA"]
SORT_ROLE = Qt.UserRole + 100
GREY = QColor("#7f8a9e")
RED = QColor("#f07178")  # Versión actual en las pestañas de actualización
GREEN = QColor("#7ed491")  # Versión nueva / versión instalada en Revertir
YELLOW = QColor("#e6b450")  # Versión anterior en Revertir
ORANGE = QColor("#e6b450")


def _version_key(version: str) -> tuple:
    parts = re.split(r"([0-9]+)", version)
    return tuple((0, int(part)) if part.isdigit() else (1, part) for part in parts)


class UpdateTableModel(QAbstractTableModel):
    def __init__(self, items: list[UpdateItem] | None = None, parent=None):
        super().__init__(parent)
        self._items: list[UpdateItem] = list(items or [])

    # --- API ---------------------------------------------------------
    def items(self) -> list[UpdateItem]:
        return self._items

    def item_at(self, row: int) -> UpdateItem:
        return self._items[row]

    def set_items(self, items: list[UpdateItem]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

    def set_held(self, names: set[str], held: bool) -> None:
        # Solo se emite dataChanged: emitir layoutChanged desde el modelo fuente
        # hace que QSortFilterProxyModel (Qt 6.12) termine en segfault y cierre
        # la aplicación. Con dataChanged el proxy se reordena solo (tiene
        # dynamicSortFilter activo) y las vistas se repintan sin tocar el layout.
        roles = [
            Qt.DisplayRole,
            Qt.ToolTipRole,
            Qt.FontRole,
            Qt.ForegroundRole,
            SORT_ROLE,
        ]
        for row, item in enumerate(self._items):
            if item.name in names and item.held != held:
                item.held = held
                self.dataChanged.emit(
                    self.index(row, 0),
                    self.index(row, len(COLUMNS) - 1),
                    roles,
                )

    # --- Qt ----------------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return COLUMNS[section]
        if role == Qt.TextAlignmentRole and orientation == Qt.Horizontal:
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        item = self._items[index.row()]
        column = index.column()

        if role == Qt.DisplayRole:
            if column == 0:
                return item.name
            if column == 1:
                return item.url.replace("https://", "").replace("http://", "")
            if column == 2:
                return item.current
            if column == 3:
                return item.new
            if column == 4:
                return item.source
            if column == 5:
                return item.state
            return None

        if role == Qt.UserRole:
            return item

        if role == SORT_ROLE:
            if column == 0:
                return item.name.lower()
            if column == 1:
                return item.url.lower()
            if column == 2:
                return _version_key(item.current)
            if column == 3:
                return _version_key(item.new)
            if column == 4:
                return item.source.lower()
            if column == 5:
                return (0 if item.held else 1, item.state.lower())
            return ""

        if role == Qt.ToolTipRole:
            lines = [item.name, item.description or "(sin descripción)"]
            lines.append(f"Versión: {item.current} → {item.new}")
            lines.append(f"Origen: {item.source}")
            if item.size:
                lines.append(f"Descarga: {item.size_human}")
            if item.kind == "aur":
                lines.append(
                    f"AUR: {item.votes if item.votes is not None else '?'} votos"
                    + (f" · popularidad {item.popularity:.2f}" if item.popularity else "")
                )
                if item.out_of_date:
                    lines.append(
                        "⚠ Marcado como desactualizado (out-of-date) en el AUR: "
                        "hay una versión más reciente pendiente de empaquetar"
                    )
            lines.append(item.url)
            return "\n".join(lines)

        if role == Qt.ForegroundRole:
            if item.held:
                return QBrush(GREY)
            if column == 2:
                return QBrush(RED)
            if column == 3:
                return QBrush(GREEN)
            if item.out_of_date:
                return QBrush(ORANGE)
            if column == 4 and item.kind == "aur":
                return QBrush(ORANGE)
            if column == 5:
                return QBrush(GREY)
            return None

        if role == Qt.FontRole and item.held:
            font = QFont()
            font.setItalic(True)
            return font

        if role == Qt.TextAlignmentRole and column in (2, 3):
            return int(Qt.AlignLeft | Qt.AlignVCenter)

        return None

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.NoItemFlags
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable


class UpdateFilterProxy(QSortFilterProxyModel):
    """Filtra por tipo (repo/AUR) y por texto de búsqueda."""

    def __init__(self, kind: str | None = None, parent=None):
        super().__init__(parent)
        self._kind = kind
        self._search = ""
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(True)

    def set_kind(self, kind: str | None) -> None:
        self._begin_filter_change()
        self._kind = kind
        self._end_filter_change()

    def set_search(self, text: str) -> None:
        self._begin_filter_change()
        self._search = text.strip().lower()
        self._end_filter_change()

    def _begin_filter_change(self) -> None:
        # Qt >= 6.10 agrupa los cambios con begin/endFilterChange(). En
        # versiones anteriores se invalida el filtro al terminar.
        begin = getattr(self, "beginFilterChange", None)
        if callable(begin):
            begin()

    def _end_filter_change(self) -> None:
        end = getattr(self, "endFilterChange", None)
        if callable(end):
            end(QSortFilterProxyModel.Direction.Rows)
            return
        invalidate = getattr(self, "invalidateRowsFilter", None)
        if callable(invalidate):
            invalidate()
        else:  # pragma: no cover - Qt antiguo
            self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if model is None:
            return False
        item = model.item_at(source_row)
        if self._kind and item.kind != self._kind:
            return False
        if self._search:
            haystack = " ".join(
                [
                    item.name,
                    item.repo,
                    item.description,
                    item.current,
                    item.new,
                ]
            ).lower()
            if self._search not in haystack:
                return False
        return True


class DowngradePackageModel(QAbstractTableModel):
    """Paquetes instalados que tienen versiones anteriores en la caché."""

    def __init__(self, candidates: list[DowngradeCandidate] | None = None, parent=None):
        super().__init__(parent)
        self._candidates: list[DowngradeCandidate] = list(candidates or [])

    def candidates(self) -> list[DowngradeCandidate]:
        return self._candidates

    def candidate_at(self, row: int) -> DowngradeCandidate:
        return self._candidates[row]

    def set_candidates(self, candidates: list[DowngradeCandidate]) -> None:
        self.beginResetModel()
        self._candidates = list(candidates)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._candidates)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(DOWNGRADE_COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return DOWNGRADE_COLUMNS[section]
        if role == Qt.TextAlignmentRole and orientation == Qt.Horizontal:
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        candidate = self._candidates[index.row()]
        column = index.column()

        if role == Qt.DisplayRole:
            if column == 0:
                return candidate.name
            if column == 1:
                return candidate.installed
            if column == 2:
                count = len(candidate.versions)
                return f"{count} versión" if count == 1 else f"{count} versiones"
            return None

        if role == Qt.UserRole:
            return candidate

        if role == SORT_ROLE:
            if column == 0:
                return candidate.name.lower()
            if column == 1:
                return _version_key(candidate.installed)
            if column == 2:
                return len(candidate.versions)
            return ""

        if role == Qt.ToolTipRole:
            lines = [
                candidate.name,
                f"Instalada: {candidate.installed}",
                "Versiones anteriores en caché:",
            ]
            for package in candidate.versions[:10]:
                lines.append(f"  {package.version}  [{package.source}]")
            if len(candidate.versions) > 10:
                lines.append(f"  … y {len(candidate.versions) - 10} más")
            return "\n".join(lines)

        if role == Qt.ForegroundRole:
            if column == 1:
                return QBrush(GREEN)
            if column == 2:
                return QBrush(YELLOW)
            return None

        return None

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.NoItemFlags
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable


class DowngradeVersionModel(QAbstractTableModel):
    """Versiones anteriores disponibles para el paquete seleccionado."""

    def __init__(self, candidate: DowngradeCandidate | None = None, parent=None):
        super().__init__(parent)
        self._candidate = candidate

    def candidate(self) -> DowngradeCandidate | None:
        return self._candidate

    def package_at(self, row: int) -> CachedPackage:
        assert self._candidate is not None
        return self._candidate.versions[row]

    def set_candidate(self, candidate: DowngradeCandidate | None) -> None:
        self.beginResetModel()
        self._candidate = candidate
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid() or self._candidate is None:
            return 0
        return len(self._candidate.versions)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(VERSION_COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return VERSION_COLUMNS[section]
        if role == Qt.TextAlignmentRole and orientation == Qt.Horizontal:
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid() or self._candidate is None:
            return None
        package = self._candidate.versions[index.row()]
        column = index.column()

        if role == Qt.DisplayRole:
            if column == 0:
                return package.version
            if column == 1:
                return package.arch
            if column == 2:
                return package.source
            if column == 3:
                return package.size_human
            if column == 4:
                return package.date_human
            return None

        if role == Qt.UserRole:
            return package

        if role == SORT_ROLE:
            if column == 0:
                return _version_key(package.version)
            if column == 1:
                return package.arch.lower()
            if column == 2:
                return package.source.lower()
            if column == 3:
                return package.size
            if column == 4:
                return package.mtime
            return ""

        if role == Qt.ToolTipRole:
            return "\n".join(
                [
                    f"{package.name} {package.version} ({package.arch})",
                    f"Caché: {package.path}",
                    f"Tamaño: {package.size_human or '?'}",
                    f"Fecha: {package.date_human or '?'}",
                    "Se instalará con: sudo pacman -U " + str(package.path),
                ]
            )

        if role == Qt.ForegroundRole:
            if column == 0:
                return QBrush(YELLOW)
            if column in (1, 2, 3, 4):
                return QBrush(GREY)

        return None

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.NoItemFlags
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable


class DowngradeFilterProxy(QSortFilterProxyModel):
    """Filtra la lista de candidatos por nombre, versión instalada o en caché."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._search = ""
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(True)

    def set_search(self, text: str) -> None:
        self._begin_filter_change()
        self._search = text.strip().lower()
        self._end_filter_change()

    def _begin_filter_change(self) -> None:
        begin = getattr(self, "beginFilterChange", None)
        if callable(begin):
            begin()

    def _end_filter_change(self) -> None:
        end = getattr(self, "endFilterChange", None)
        if callable(end):
            end(QSortFilterProxyModel.Direction.Rows)
            return
        invalidate = getattr(self, "invalidateRowsFilter", None)
        if callable(invalidate):
            invalidate()
        else:  # pragma: no cover - Qt antiguo
            self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if model is None:
            return False
        candidate = model.candidate_at(source_row)
        if not self._search:
            return True
        haystack = " ".join(
            [candidate.name, candidate.installed]
            + [package.version for package in candidate.versions]
        ).lower()
        return self._search in haystack

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        # Qt no compara de forma fiable las tuplas Python que devuelve
        # SORT_ROLE para priorizar los paquetes con caché. Se comparan aquí.
        model = self.sourceModel()
        if model is None:
            return super().lessThan(left, right)
        left_value = model.data(left, SORT_ROLE)
        right_value = model.data(right, SORT_ROLE)
        try:
            return left_value < right_value
        except TypeError:
            return super().lessThan(left, right)
