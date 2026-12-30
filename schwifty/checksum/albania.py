from __future__ import annotations

from typing import ClassVar

from schwifty import checksum
from schwifty._compat import override
from schwifty.domain import Component


@checksum.register("AL")
class DefaultAlgorithm(checksum.Algorithm):
    """The check digit of the Albanian national identification code (NIC).

    The 8th digit of the BBAN checks the bank and branch code, weighted with 9, 7, 3, 1, 9, 7, 3
    from left to right, as defined in annex 4 of the `Bank of Albania regulation 26/2022`_. The
    account number has no check digit that is common to all banks.

    .. _Bank of Albania regulation 26/2022:
       https://www.bankofalbania.org/rc/doc/IBAN_Regulation_26774.pdf
    """

    name = "default"
    accepts: ClassVar[list[Component]] = [Component.BANK_CODE, Component.BRANCH_CODE]

    @override
    def compute(self, components: list[str]) -> str:
        return str(-checksum.weighted("".join(components), 10, [9, 7, 3, 1, 9, 7, 3]) % 10)
