from __future__ import annotations

from typing import ClassVar

from schwifty import checksum
from schwifty._compat import override
from schwifty.domain import Component


def check_digit(digits: str) -> str:
    """Return the check digit for ``digits``, weighted with 9, 7, 3, 1 from left to right."""
    return str(-checksum.weighted(digits, 10, [9, 7, 3, 1] * 4) % 10)


@checksum.register("HU")
class DefaultAlgorithm(checksum.Algorithm):
    """The two check digits of a Hungarian account number.

    The 8th digit checks the bank and branch code and the 24th digit checks the account number
    between them, as defined in annex 1 of the `MNB decree 35/2017 (XII. 14.)`_. The 8th digit is
    the first one of the account code, the 24th is the national checksum digit of the BBAN.

    Domestic account numbers may have 16 instead of 24 digits, with the check digit at the end.
    They are padded with zeros on the right in the BBAN, which leaves the weighted sum unchanged,
    so they don't have to be told apart.

    .. _MNB decree 35/2017 (XII. 14.): https://net.jogtar.hu/jogszabaly?docid=a1700035.mnb
    """

    name = "default"
    accepts: ClassVar[list[Component]] = [
        Component.BANK_CODE,
        Component.BRANCH_CODE,
        Component.ACCOUNT_CODE,
    ]

    @override
    def compute(self, components: list[str]) -> str:
        [_, _, account_code] = components
        return check_digit(account_code[1:])

    @override
    def validate(self, components: list[str], expected: str) -> bool:
        [bank_code, branch_code, account_code] = components
        if not account_code:
            return False
        return (
            check_digit(bank_code + branch_code) == account_code[0]
            and self.compute(components) == expected
        )

    @override
    def solve(self, components: list[str]) -> list[str] | None:
        # The check digit of the bank and branch code is part of the account code.
        [bank_code, branch_code, account_code] = components
        return [bank_code, branch_code, check_digit(bank_code + branch_code) + account_code[1:]]
