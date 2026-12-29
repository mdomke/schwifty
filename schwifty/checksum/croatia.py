from __future__ import annotations

from typing import ClassVar

from schwifty import checksum
from schwifty._compat import override
from schwifty.domain import Component


def check_digit(digits: str) -> str:
    """Return the ISO 7064 MOD 11,10 check digit for ``digits``."""
    product = 10
    for digit in digits:
        product = ((product + int(digit)) % 10 or 10) * 2 % 11
    return str((11 - product) % 10)


@checksum.register("HR")
class DefaultAlgorithm(checksum.Algorithm):
    """The two check digits of a Croatian account number.

    The last digit of the bank code and the last digit of the account code check the digits in
    front of them, as defined in articles 10 and 11 of the `decision on transaction accounts`_ of
    the Croatian National Bank.

    .. _decision on transaction accounts:
       https://narodne-novine.nn.hr/clanci/sluzbeni/full/2025_01_13_123.html
    """

    name = "default"
    accepts: ClassVar[list[Component]] = [
        Component.BANK_CODE,
        Component.ACCOUNT_CODE,
    ]

    @override
    def compute(self, components: list[str]) -> str:
        # Both check digits are part of the given codes, there is no field of their own to fill.
        return ""

    @override
    def validate(self, components: list[str], expected: str) -> bool:
        return self.solve(components) == components

    @override
    def solve(self, components: list[str]) -> list[str] | None:
        # The structure of a BBAN isn't checked before its checksum, so there can be letters.
        if not all(code.isdecimal() for code in components):
            return None
        return [code[:-1] + check_digit(code[:-1]) for code in components]
