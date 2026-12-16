"""Modelo de datos independiente de la interfaz gráfica."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class UpdateItem:
    """Una actualización disponible."""

    name: str
    kind: str  # "repo" | "aur"
    repo: str  # core, extra, multilib, aur, ...
    current: str
    new: str
    url: str = ""
    description: str = ""
    arch: str = ""
    size: int = 0
    held: bool = False
    votes: int | None = None
    popularity: float | None = None
    out_of_date: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def source(self) -> str:
        return "aur" if self.kind == "aur" else (self.repo or "?")

    @property
    def state(self) -> str:
        if self.held:
            return "EN ESPERA"
        if self.out_of_date:
            return "AUR OBSOLETO"
        return "—"

    @property
    def size_human(self) -> str:
        if not self.size:
            return ""
        value = float(self.size)
        for unit in ("B", "KiB", "MiB", "GiB"):
            if value < 1024 or unit == "GiB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return ""

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("extra", None)
        data["source"] = self.source
        data["state"] = self.state
        data["size_human"] = self.size_human
        return data
