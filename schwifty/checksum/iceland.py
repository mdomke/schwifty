from __future__ import annotations

import string
from typing import ClassVar

from schwifty import checksum
from schwifty._compat import override
from schwifty.domain import Component


CHECK_DIGIT_INDEX = 8


@checksum.register("IS")
class DefaultAlgorithm(checksum.Algorithm):
    """Check digit of the account holder's national identification number (kennitala).

    The numbers of individuals have been issued without a calculated check digit since 2026-12-14,
    so only those of organisations, which start with 4 to 7, are checked.

    See https://www.skra.is/folk/eg-i-thjodskra/um-kennitolur/kennitolur-an-vartolu/ for more
    information
    """

    name = "default"
    accepts: ClassVar[list[Component]] = [
        Component.ACCOUNT_HOLDER_ID,
    ]

    @override
    def compute(self, components: list[str]) -> str:
        [account_holder_id] = components
        weights = [3, 2, 7, 6, 5, 4, 3, 2]
        remainder = checksum.weighted(account_holder_id, 11, weights)
        return str(remainder) if remainder == 0 else str(11 - remainder)

    @override
    def validate(self, components: list[str], expected: str) -> bool:
        [account_holder_id] = components
        if len(account_holder_id) <= CHECK_DIGIT_INDEX:
            return False
        if account_holder_id[0] not in "4567":
            return True
        return self.compute(components) == account_holder_id[CHECK_DIGIT_INDEX]

    @override
    def solve(self, components: list[str]) -> list[str] | None:
        # The check digit sits at a fixed position in the account holder id and does
        # not feed back into its own computation, so trying every value there yields
        # the single calculated one -- or none when the id requires a check digit of 10.
        [account_holder_id] = components
        for digit in string.digits:
            candidate = (
                account_holder_id[:CHECK_DIGIT_INDEX]
                + digit
                + account_holder_id[CHECK_DIGIT_INDEX + 1 :]
            )
            if self.compute([candidate]) == digit:
                return [candidate]
        return None
