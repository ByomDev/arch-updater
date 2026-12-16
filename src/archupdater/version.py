"""Comparación de versiones al estilo Arch (vercmp).

Se usa el binario ``vercmp`` de pacman cuando está disponible (es la fuente
autoritativa). Si no existe, se intenta ``pyalpm`` y, como último recurso, una
implementación Python razonable del algoritmo de pacman.
"""

from __future__ import annotations

import ctypes
import shutil
import subprocess

_ALPM_VERCMP = None
_ALPM_LOADED = False


def _load_alpm_vercmp():
    global _ALPM_VERCMP, _ALPM_LOADED
    if _ALPM_LOADED:
        return _ALPM_VERCMP
    _ALPM_LOADED = True
    for name in ("libalpm.so", "libalpm.so.15", "libalpm.so.14"):
        try:
            lib = ctypes.CDLL(name)
            fn = lib.alpm_pkg_vercmp
            fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
            fn.restype = ctypes.c_int
            _ALPM_VERCMP = fn
            return _ALPM_VERCMP
        except (OSError, AttributeError):
            continue
    return None


def _split_evr(version: str) -> tuple[int, str, str]:
    """Separa epoch:version-release."""
    epoch = 0
    rest = version.strip()
    if ":" in rest:
        raw_epoch, rest = rest.split(":", 1)
        try:
            epoch = int(raw_epoch)
        except ValueError:
            epoch = 0
    if "-" in rest:
        ver, rel = rest.rsplit("-", 1)
    else:
        ver, rel = rest, ""
    return epoch, ver, rel


def _segments(text: str) -> list[tuple[int, str]]:
    """Divide en segmentos numéricos (0) y alfabéticos (1), ignorando separadores."""
    out: list[tuple[int, str]] = []
    i = 0
    length = len(text)
    while i < length:
        char = text[i]
        if not char.isalnum():
            i += 1
            continue
        j = i
        if char.isdigit():
            while j < length and text[j].isdigit():
                j += 1
            raw = text[i:j].lstrip("0") or "0"
            out.append((0, raw))
        else:
            while j < length and text[j].isalpha():
                j += 1
            out.append((1, text[i:j]))
        i = j
    return out


def _compare_segment(a: tuple[int, str], b: tuple[int, str]) -> int:
    if a[0] != b[0]:
        # Un segmento numérico es más nuevo que uno alfabético.
        return 1 if a[0] == 0 else -1
    if a[0] == 0:
        if len(a[1]) != len(b[1]):
            return 1 if len(a[1]) > len(b[1]) else -1
    if a[1] == b[1]:
        return 0
    return 1 if a[1] > b[1] else -1


def _rpmvercmp(a: str, b: str) -> int:
    if a == b:
        return 0
    seg_a = _segments(a)
    seg_b = _segments(b)
    for one, two in zip(seg_a, seg_b):
        result = _compare_segment(one, two)
        if result:
            return result
    if len(seg_a) == len(seg_b):
        return 0

    # Regla de pacman para el "desempate" final: un segmento alfabético
    # restante hace que esa versión sea más antigua (1.0rc1 < 1.0), mientras
    # que un segmento numérico restante la hace más nueva (1.0.1 > 1.0).
    a_is_longer = len(seg_a) > len(seg_b)
    extra = seg_a[len(seg_b)] if a_is_longer else seg_b[len(seg_a)]
    if extra[0] == 1:  # alfabético
        return -1 if a_is_longer else 1
    return 1 if a_is_longer else -1


def _vercmp_fallback(a: str, b: str) -> int:
    epoch_a, ver_a, rel_a = _split_evr(a)
    epoch_b, ver_b, rel_b = _split_evr(b)
    if epoch_a != epoch_b:
        return 1 if epoch_a > epoch_b else -1
    result = _rpmvercmp(ver_a, ver_b)
    if result:
        return result
    return _rpmvercmp(rel_a, rel_b)


def vercmp(a: str, b: str) -> int:
    """Devuelve -1, 0 o 1 comparando dos versiones de paquete."""
    if a == b:
        return 0

    alpm_fn = _load_alpm_vercmp()
    if alpm_fn is not None:
        result = int(alpm_fn(a.encode("utf-8"), b.encode("utf-8")))
        return 1 if result > 0 else (-1 if result < 0 else 0)

    executable = shutil.which("vercmp")
    if executable:
        try:
            proc = subprocess.run(
                [executable, a, b],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if proc.returncode == 0:
                return int(proc.stdout.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    try:  # pragma: no cover - depende de pyalpm
        import pyalpm  # type: ignore

        return int(pyalpm.vercmp(a, b))
    except Exception:
        pass

    return _vercmp_fallback(a, b)
