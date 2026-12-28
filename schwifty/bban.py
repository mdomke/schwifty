from __future__ import annotations

import warnings
from collections.abc import Mapping
from random import Random
from typing import Any
from typing import Self

from rstr import Xeger

from schwifty import common
from schwifty import exceptions
from schwifty import registry
from schwifty._compat import override
from schwifty.bic import BIC
from schwifty.checksum import Algorithm
from schwifty.checksum import algorithms
from schwifty.domain import Bank
from schwifty.domain import BankStatus
from schwifty.domain import Component
from schwifty.domain import IBANSpec
from schwifty.domain import lookup_rank
from schwifty.domain import Range
from schwifty.domain import SEPAScheme


# The national checksum is now constructed rather than guessed, so a valid BBAN is
# found on the first attempt for virtually every country and method. The only residual
# regeneration is for the German mod-11 methods where roughly 1 in 11 random account
# bodies admits no valid check digit at all (the computation lands on the reserved
# remainder); those bodies are simply regenerated. This bound only backstops that
# regeneration -- at that ~90% per-attempt success rate exhausting it is impossible in
# practice (~0.1**200).
_MAX_RANDOM_ATTEMPTS = 200


def _get_bban_spec(country_code: str) -> IBANSpec:
    return registry.get_iban_spec(country_code)


def _get_bank(country_code: str, bank_code: str) -> Bank | None:
    banks = registry.get_banks_by_code(country_code, bank_code)
    if not banks:
        return None
    # A national registry lists one record per branch, so a bank code can map to
    # several entries. Prefer the record that ranks highest, i.e. an active one and the
    # institution's own record among those, so that ``bank`` and ``bic`` describe the same
    # institution, the way ``BIC.candidates_from_bank_code`` already does.
    return max(banks, key=lookup_rank)


def _get_random_bank(country_code: str, random: Random) -> Bank | None:
    # Random BBANs should look like current ones, so retired bank codes are never picked.
    banks = [
        bank
        for bank in registry.get_banks_by_country(country_code)
        if bank.status is BankStatus.ACTIVE
    ]
    return random.choice(banks) if banks else None


def _get_national_checksum_algorithm(country_code: str, bank: Bank | None) -> Algorithm | None:
    algo_name = bank.checksum_algo if bank is not None else "default"
    return algorithms.get(f"{country_code}:{algo_name}")


def compute_national_checksum(country_code: str, components: dict[Component, str]) -> str:
    algo = algorithms.get(f"{country_code}:default")
    if algo is None:
        return ""

    return algo.compute([components[key] for key in algo.accepts])


def _split_branch_code(
    components: dict[Component, str],
    ranges: dict[Component, Range],
    values: Mapping[str | Component, Any] | None = None,
) -> None:
    bank_code_length = ranges[Component.BANK_CODE].length
    branch_code_length = ranges[Component.BRANCH_CODE].length

    raw_branch_code = "" if values is None else (values.get(Component.BRANCH_CODE) or "")
    bank_code = components[Component.BANK_CODE]
    if (
        not common.clean(raw_branch_code)
        and len(bank_code) == bank_code_length + branch_code_length
    ):
        components[Component.BRANCH_CODE] = bank_code[
            bank_code_length : bank_code_length + branch_code_length
        ]
        components[Component.BANK_CODE] = bank_code[:bank_code_length]


def _validate_components(
    country_code: str,
    spec: IBANSpec,
    values: Mapping[str, str],
    *,
    reject_foreign: bool = True,
) -> None:
    """Reject component names that would otherwise be silently dropped.

    An unknown name is usually a typo, and a component the country's BBAN
    does not have (such as a branch code for DE) cannot be honoured either;
    generating a BBAN without it would produce a different account than the
    caller asked for. Empty values are accepted, since ``IBAN.generate()``
    always passes ``branch_code``, empty when not given.
    """
    for name, value in values.items():
        if name not in {component.value for component in Component}:
            raise exceptions.SchwiftyException(f"Unknown BBAN component {name!r}")
        if (
            reject_foreign
            and common.clean(value)
            and (not spec.has_positions or spec.positions[Component(name)].is_empty)
        ):
            raise exceptions.SchwiftyException(
                f"{name!r} is not a BBAN component of {country_code}"
            )


_LENGTH_ERRORS = {
    Component.BANK_CODE: exceptions.InvalidBankCode,
    Component.BRANCH_CODE: exceptions.InvalidBranchCode,
    Component.ACCOUNT_CODE: exceptions.InvalidAccountCode,
    Component.ACCOUNT_ID: exceptions.InvalidAccountCode,
    Component.ACCOUNT_TYPE: exceptions.InvalidAccountCode,
    Component.ACCOUNT_HOLDER_ID: exceptions.InvalidAccountCode,
}


class BBAN(common.Base):
    """The Basic Bank Account Number (BBAN).

    The format is decided by the national central bank or designated payment authority of each
    country.

    Examples:

        Most commonly :class:`.BBAN`-objects are created implicitly by the :class:`.IBAN`-class, but
        they can also be instantiated like so::

            >>> BBAN.from_components("DE", account_code="0532013000", bank_code="37040044")
            <BBAN=370400440532013000>

    Args:
        country_code (str): A two-letter ISO 3166-1 compliant country code
        value (str): The country specific BBAN value.

    .. versionadded:: 2024.01.1
    """

    def __new__(cls: type[Self], country_code: str, value: str, **kwargs: Any) -> Self:
        return super().__new__(cls, value, **kwargs)

    def __init__(self, country_code: str, value: str) -> None:
        self.country_code = common.clean(country_code)

    # BBAN.__new__ needs both values when pickle reconstructs the object.
    def __getnewargs__(self) -> tuple[str, str]:  # type: ignore[override]
        return (self.country_code, self.compact)

    @override
    def __deepcopy__(self, memo: dict[str, Any] | None = None) -> Self:
        return self.__class__(self.country_code, self.compact)

    @classmethod
    def from_components(cls, country_code: str, **values: str) -> BBAN:
        """Generate a BBAN from its national components.

        The currently supported ``values`` are

            * ``bank_code``,
            * ``branch_code``
            * ``account_code``
            * ``account_id``
            * ``account_type``
            * ``account_holder_id``
            * ``currency_code``
            * ``national_checksum_digits``

        Args:
            country_code (str): The ISO 3166 alpha-2 country code.
            values: The country specific BBAN components.

        Raises:
            SchwiftyException: If BBAN generation for the country code is not supported.
            InvalidAccountCode: If the account code or related account component exceeds its
                maximum size.
            InvalidBankCode: If the bank code exceeds the maximum size.
            InvalidBranchCode: If the branch code exceeds the maximum size.
            InvalidStructure: If any other component exceeds the maximum size.
        """
        country_code = common.clean(country_code)
        spec = _get_bban_spec(country_code)
        _validate_components(country_code, spec, values, reject_foreign=spec.has_positions)
        if not spec.has_positions:
            raise exceptions.SchwiftyException(f"BBAN generation for {country_code} not supported")

        ranges = spec.positions
        components: dict[Component, str] = {}
        for key, range_ in ranges.items():
            components[key] = common.clean(values.get(key, "")).zfill(range_.length)

        _split_branch_code(components, ranges, values)

        for component, range_ in ranges.items():
            if range_.is_empty:
                continue
            if len(components[component]) > range_.length:
                name = component.replace("_", " ").capitalize()
                error = _LENGTH_ERRORS.get(component, exceptions.InvalidStructure)
                raise error(f"{name} exceeds maximum size {range_.length}")

        checksum = compute_national_checksum(country_code, components)
        if checksum:
            components[Component.NATIONAL_CHECKSUM_DIGITS] = checksum

        bban = "0" * spec.bban_length
        for key, value in components.items():
            range_ = ranges[key]
            if range_.is_empty:
                continue
            bban = bban[: range_.start] + value + bban[range_.end :]

        return cls(country_code, bban)

    @classmethod
    def random(
        cls,
        country_code: str = "",
        random: Random | None = None,
        use_registry: bool = True,
        **values: str,
    ) -> BBAN:
        """Generate a random BBAN.

        With no further arguments a random bank from the registry will be selected as basis for the
        bank code and the BBAN structure. All other components, e.g. the account code will be
        generated with the alphabet allowed by the BBAN spec.

        If a ``country_code`` is provided the possible values will be limited to banks of the
        respective country. Additional components of the IBAN (e.g. the bank code) can be provided
        as keyword arguments to further narrow down the genreated values.

        If ``use_registry`` is set to ``False`` no bank is picked from schwifty's registry and a
        completely random bank code will be generated instead. A bank code that is passed in is
        still looked up in the registry either way, so that the national check digits are computed
        with the checksum method of that bank.

        Args:
            country_code (str): The ISO 3166 alpha-2 country code.
            random (Random): An alternative random number generator.
            use_registry (bool): Select a random bank from the existing bank registry if available.
            values: The country specific BBAN components that should be taken as is and not be
                    generated.
        Raises:
            GenerateRandomOverflowError: If no valid random value can be gerated after multiple
                                         tries.
        """
        if random is None:
            random = Random()  # noqa: S311

        country_code = common.clean(country_code)
        if not country_code:
            country_code = random.choice(registry.get_countries())

        xeger = Xeger(random)
        spec = _get_bban_spec(country_code)
        _validate_components(country_code, spec, values)
        bank: Bank | None
        lookup_by = spec.bic_lookup_components or [Component.BANK_CODE]
        if spec.has_positions and all(component in values for component in lookup_by):
            # Resolve the bank the way validation does: from the pinned lookup components, cut
            # to their length in the BBAN, so the check digit is solved for that bank's method.
            lookup_key = "".join(
                values[component][: spec.positions[component].length] for component in lookup_by
            )
            bank = _get_bank(country_code, lookup_key)
        else:
            bank = _get_random_bank(country_code, random) if use_registry else None

        if not spec.has_positions:
            return cls(country_code, xeger.xeger(spec.regex).upper())

        ranges = spec.positions
        algo = _get_national_checksum_algorithm(country_code, bank)

        # Most countries carry the national checksum in its own BBAN field, which
        # ``from_components`` fills in deterministically, so the first iteration
        # already yields a valid BBAN. When the check digit is instead embedded
        # inside the account code (e.g. the many German methods) we don't guess:
        # ``algo.solve`` splices a valid check digit into the random account code.
        # The loop only re-runs on the rare occasions where a particular random
        # account body admits no valid check digit for the selected method.
        for _ in range(_MAX_RANDOM_ATTEMPTS):
            bban = xeger.xeger(spec.regex).upper()
            components: dict[Component, str] = {}
            for key, range_ in ranges.items():
                if (value := values.get(key)) is not None:
                    components[key] = value
                else:
                    bank_value = getattr(bank, key.value, None) if bank is not None else None
                    components[key] = (
                        bank_value or spec.defaults.get(f"default_{key.value}") or range_.cut(bban)
                    )

            _split_branch_code(components, ranges, values)

            for key, value in components.items():
                components[key] = value[: ranges[key].length]

            # Turn the randomly generated check digit(s) into a valid one instead of
            # rejecting and retrying. Skipped when the caller pinned every component
            # the algorithm consumes, since there is nothing left to adjust.
            if algo is not None and not any(
                component.value in values for component in algo.accepts
            ):
                solved = algo.solve([components[component] for component in algo.accepts])
                if solved is None:
                    continue
                for component, value in zip(algo.accepts, solved, strict=True):
                    components[component] = value

            try:
                bban = cls.from_components(
                    country_code, **{key.value: value for key, value in components.items()}
                )
                # Generating a value is not a validation request: where the national
                # checksum cannot be verified there is nothing to retry for and nothing to
                # report, so the check (and the warning it would emit) is left out.
                if _get_national_checksum_algorithm(bban.country_code, bban.bank) is not None:
                    bban.validate_national_checksum()
            except exceptions.SchwiftyException:
                continue
            return bban
        raise exceptions.GenerateRandomOverflowError

    def validate_national_checksum(self) -> bool:
        """bool: Validate the national checksum digits.

        Raises:
            InvalidBBANChecksum: If the country specific BBAN checksum is invalid.

        Note:
            Where the country's BBAN specification declares national check digits but no
            algorithm is registered to verify them, the digits are accepted unchecked and a
            :class:`.NationalChecksumNotVerified` warning is emitted, since a missing
            algorithm must not reject an otherwise valid BBAN. Turn the warning into an error
            with ``warnings.simplefilter("error", NationalChecksumNotVerified)`` to fail
            instead of passing.
        """
        algo = _get_national_checksum_algorithm(self.country_code, self.bank)
        if algo is None:
            position = self.spec.positions.get(Component.NATIONAL_CHECKSUM_DIGITS) or Range(0, 0)
            if not position.is_empty:
                warnings.warn(
                    f"No national checksum algorithm is registered for {self.country_code}: "
                    "the national check digits were not verified",
                    exceptions.NationalChecksumNotVerified,
                    stacklevel=2,
                )
            return True
        components = [self._get_component(component) for component in algo.accepts]
        if not algo.validate(components, self.national_checksum_digits):
            raise exceptions.InvalidBBANChecksum("Invalid national checksum")
        return True

    def _get_component(self, component_type: Component) -> str:
        position = self.spec.positions.get(component_type) or Range(0, 0)
        return self._get_slice(position.start, position.end)

    @property
    def spec(self) -> IBANSpec:
        """IbanSpec: The country specific BBAN specification."""
        return _get_bban_spec(self.country_code)

    @property
    def is_aspirational(self) -> bool:
        """bool: Is the country's IBAN format reserved but not yet in the official IBAN registry.

        Aspirational IBANs are syntactically valid, but may be rejected by banking systems.

        .. versionadded:: 2026.10.1
        """
        return self.spec.aspirational

    @property
    def _bank_lookup_key(self) -> str:
        lookup_by = self.spec.bic_lookup_components or [Component.BANK_CODE]
        return "".join(self._get_component(component) for component in lookup_by)

    @property
    def bic(self) -> BIC | None:
        """BIC or None: The BIC associated to the BBAN's bank-code.

        If the bank code is not available in schwifty's registry ``None`` is returned.
        """
        try:
            return BIC.from_bank_code(self.country_code, self._bank_lookup_key)
        except exceptions.SchwiftyException:
            return None

    @property
    def sepa_schemes(self) -> frozenset[SEPAScheme]:
        """frozenset[SEPAScheme]: The SEPA schemes that the bank of this BBAN takes part in.

        These are the schemes of the BIC that :attr:`bic` returns, see :attr:`.BIC.sepa_schemes`.
        The set is empty if the bank code or its BIC is unknown, which means that the
        participation is unknown, not that the bank takes part in none.

        Examples:
            >>> from schwifty.domain import SEPAScheme
            >>> SEPAScheme.CORE_DIRECT_DEBIT in BBAN("DE", "370400440532013000").sepa_schemes
            True

        .. versionadded:: 2026.11.2
        """
        bic = self.bic
        return bic.sepa_schemes if bic is not None else frozenset()

    @property
    def national_checksum_digits(self) -> str:
        """str: National checksum digits if available."""
        return self._get_component(Component.NATIONAL_CHECKSUM_DIGITS)

    @property
    def bank_code(self) -> str:
        """str: The country specific bank-code."""
        return self._get_component(Component.BANK_CODE)

    @property
    def branch_code(self) -> str:
        """str: The branch-code of the bank if available."""
        return self._get_component(Component.BRANCH_CODE)

    @property
    def account_code(self) -> str:
        """str: The domestic account-code"""
        return self._get_component(Component.ACCOUNT_CODE)

    @property
    def account_id(self) -> str:
        """str: Holder specific account identification.

        This is currently only available for Brazil.
        """
        return self._get_component(Component.ACCOUNT_ID)

    @property
    def account_type(self) -> str:
        """str: Account type specifier.

        This value is only available for Seychelles, Brazil and Bulgaria.
        """
        return self._get_component(Component.ACCOUNT_TYPE)

    @property
    def account_holder_id(self) -> str:
        """str: Account holder's national identification.

        This value is only available for Iceland.
        """
        return self._get_component(Component.ACCOUNT_HOLDER_ID)

    @property
    def currency_code(self) -> str:
        """str: The account's currency code.

        This value is only available for Mauretania, Seychelles and Guatemala.
        """
        return self._get_component(Component.CURRENCY_CODE)

    @property
    def bank(self) -> Bank | None:
        """Bank | None: The information of bank related to this BBANs bank code."""
        return _get_bank(self.country_code, self._bank_lookup_key)

    @property
    def bank_name(self) -> str | None:
        """str or None: The name of the bank associated with the IBAN bank code.

        Examples:
            >>> BBAN("DE", "370400440532013000").bank_name
            'Commerzbank'
        """
        return None if self.bank is None else self.bank.name

    @property
    def bank_short_name(self) -> str | None:
        """str or None: The name of the bank associated with the IBAN bank code.

        Examples:
            >>> BBAN("DE", "370400440532013000").bank_short_name
            'Commerzbank Köln'
        """
        return None if self.bank is None else self.bank.short_name
