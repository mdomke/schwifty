from __future__ import annotations

import abc
import string
from collections.abc import Callable
from collections.abc import Iterable
from importlib import import_module
from pathlib import Path
from typing import ClassVar

from schwifty import exceptions
from schwifty._compat import override
from schwifty.domain import Component


_alphabet: str = string.digits + string.ascii_uppercase
_NUMERIFY_MAP: dict[str, str] = {c: str(i) for i, c in enumerate(_alphabet)}


def numerify(value: str) -> int:
    try:
        return int("".join(_NUMERIFY_MAP[c] for c in value))
    except (KeyError, ValueError) as err:
        raise exceptions.InvalidStructure(f"Invalid characters in '{value}'") from err


def iso7064(
    n: int,
    mod: int,
    post_process: Callable[[int], int],
    n_digits: int = 2,
) -> str:
    return f"{post_process(n % mod):0{n_digits}d}"


def weighted(
    value: Iterable[str],
    mod: int,
    weights: Iterable[int],
) -> int:
    try:
        return sum(n * int(c) for n, c in zip(weights, value, strict=False)) % mod
    except ValueError as err:
        raise exceptions.InvalidStructure("Non-digit character in checksum input") from err


def luhn(value: str) -> str:
    try:
        numerical = "".join(_NUMERIFY_MAP[n] for n in value)
    except KeyError as err:
        raise exceptions.InvalidStructure(f"Invalid characters in '{value}'") from err
    processed = "".join(str((2 - i % 2) * int(n)) for i, n in enumerate(reversed(numerical)))
    return str((10 - sum(int(n) for n in processed)) % 10)


class Algorithm(metaclass=abc.ABCMeta):
    name: ClassVar[str]
    accepts: ClassVar[list[Component]] = [
        Component.BANK_CODE,
        Component.BRANCH_CODE,
        Component.ACCOUNT_CODE,
    ]

    def get_component(self, values: list[str], component: Component) -> str:
        """Return the value of ``component`` from ``values``.

        ``values`` holds the component values in the order of :attr:`accepts`.
        """
        return values[self.accepts.index(component)]

    @abc.abstractmethod
    def compute(self, components: list[str]) -> str:
        pass

    def validate(self, components: list[str], expected: str) -> bool:
        return self.compute(components) == expected

    def solve(self, components: list[str]) -> list[str] | None:
        """Return ``components`` adjusted so that the checksum validates.

        Algorithms whose checksum occupies its own BBAN field are fully
        determined by their inputs, so there is nothing to adjust and the
        components are returned unchanged (the caller writes the computed
        checksum into the separate field). Algorithms that embed a check digit
        inside one of the accepted components override this to splice in a valid
        check digit, returning ``None`` when the given input admits no valid one.
        """
        return components


class ISO7064_mod97_10(Algorithm):  # noqa: N801
    def post_process(self, r: int) -> int:
        return 98 - r

    def pre_process(self, components: list[str]) -> int:
        return numerify("".join(components)) * 100

    @override
    def compute(self, components: list[str]) -> str:
        return iso7064(self.pre_process(components), 97, self.post_process)


algorithms: dict[str, Algorithm] = {}


def register(*prefixes: str) -> Callable[[type[Algorithm]], type[Algorithm]]:
    def wrapper(algorithm_cls: type[Algorithm]) -> type[Algorithm]:
        key = algorithm_cls.name
        for prefix in prefixes:
            algorithms[f"{prefix}:{key}"] = algorithm_cls()
        return algorithm_cls

    return wrapper


this = Path(__file__)
for path in this.parent.glob("*.py"):
    if path == this:
        continue
    import_module(f"schwifty.checksum.{path.stem}")
