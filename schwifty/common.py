from __future__ import annotations

import re
from typing import Any
from typing import Self


_clean_regex = re.compile(r"\s+")


class Base(str):
    def __new__(cls: type[Self], value: str, **kwargs: Any) -> Self:
        return super().__new__(cls, clean(value))

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}={self!s}>"

    def __deepcopy__(self, memo: dict[str, Any] | None = None) -> Self:
        return self.__class__(str(self), allow_invalid=True)

    @property
    def compact(self) -> str:
        """str: Compact representation of the code. It's preferable to call ``str(obj)``"""
        return str(self)

    @property
    def length(self) -> int:
        """int: Length of the compact code. It's preferable to call ``len(obj)``"""
        return len(self)

    def _get_slice(self, start: int, end: int | None = None) -> str:
        if start < len(self) and (end is None or end <= len(self)):
            return self[start:end]
        return ""


def clean(s: str) -> str:
    return _clean_regex.sub("", s).upper()
