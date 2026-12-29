from __future__ import annotations

import re
from random import Random
from typing import Any
from typing import TYPE_CHECKING

from pycountry import countries  # type: ignore
from pycountry.db import Data  # type: ignore

from schwifty import common
from schwifty import exceptions
from schwifty import registry
from schwifty.bban import BBAN
from schwifty.bic import BIC
from schwifty.checksum import ISO7064_mod97_10
from schwifty.checksum import numerify
from schwifty.domain import Bank
from schwifty.domain import IBANSpec
from schwifty.domain import SEPAScheme


_IBAN_STRUCTURE_RE = re.compile(r"[A-Z]{2}\d{2}[A-Z0-9]+")
_iso7064_mod97_10 = ISO7064_mod97_10()


if TYPE_CHECKING:
    from pydantic import GetCoreSchemaHandler
    from pydantic import GetJsonSchemaHandler
    from pydantic import ValidatorFunctionWrapHandler
    from pydantic.json_schema import JsonSchemaValue
    from pydantic_core.core_schema import CoreSchema
    from pydantic_core.core_schema import NoInfoWrapValidatorFunction


class IBAN(common.Base):
    """The IBAN object.

    Examples:

        You create a new IBAN object by supplying an IBAN code in text form. The IBAN
        is validated behind the scenes and you can then access all relevant components
        as properties::

            >>> iban = IBAN('DE89 3704 0044 0532 0130 00')
            >>> iban.account_code
            '0532013000'
            >>> iban.bank_code
            '37040044'
            >>> iban.country_code
            'DE'
            >>> iban.checksum_digits
            '89'
            >>> iban.bban
            <BBAN=370400440532013000>


    Args:
        iban (str): The IBAN code.
        allow_invalid (bool): If set to `True` IBAN validation is skipped on instantiation.
        validate_bban (bool): If set to `True` also check the country specific checksum of the BBAN.
                              Countries without a registered checksum algorithm are reported with a
                              :class:`.NationalChecksumNotVerified` warning instead.

    Raises:
        InvalidStructure: If the IBAN contains invalid characters or the BBAN does not match the
                          country specific format.
        InvalidChecksumDigits: If the IBAN's checksum is invalid.
        InvalidBBANChecksum: If the country specific BBAN checksum is invalid and `validate_bban`
                             was set to `True`.
        InvalidLength: If the length does not match the country specific specification.

    .. versionchanged:: 2021.05.1
        Added the `validate_bban` parameter that controls if the country specific checksum within
        the BBAN is also validated.
    .. versionchanged:: 2023.10.0
        The :class:`.IBAN` is now a subclass of :class:`str` and supports all its methods.
    .. versionchanged:: 2024.01.1
        Added the :attr:`.bban`-attribute that provideds all country specific account and bank
        information.
    """

    def __init__(self, iban: str, allow_invalid: bool = False, validate_bban: bool = False) -> None:
        super().__init__()
        self.bban = BBAN(self.country_code, self._get_slice(start=4))
        if not allow_invalid:
            self.validate(validate_bban)

    @classmethod
    def from_bban(
        cls,
        country_code: str,
        bban: str | BBAN,
        allow_invalid: bool = False,
        validate_bban: bool = False,
    ) -> IBAN:
        """Create an IBAN from a given BBAN.

        This will automatically calculate the IBAN checksum digits.

        Args:
            country_code (str): The ISO 3166 alpha-2 country code.
            bban (str or BBAN): The national Basic Bank Account Number.
            allow_invalid (bool): If set to `True` IBAN validation is skipped on instantiation.
            validate_bban (bool): If set to `True` also check the country specific checksum.

        .. versionadded:: 2024.01.2
        """
        country_code = common.clean(country_code)
        bban = common.clean(bban)
        return cls(
            country_code + _iso7064_mod97_10.compute([bban, country_code]) + bban,
            allow_invalid=allow_invalid,
            validate_bban=validate_bban,
        )

    @classmethod
    def generate(
        cls,
        country_code: str,
        bank_code: str,
        account_code: str,
        branch_code: str = "",
        **kwargs: Any,
    ) -> IBAN:
        """Generate an IBAN from it's components.

        If the bank-code and/or account-number have less digits than required by their
        country specific representation, the respective component is padded with zeros.

        Examples:

            To generate an IBAN do the following::

                >>> bank_code = '37040044'
                >>> account_code = '532013000'
                >>> iban = IBAN.generate('DE', bank_code, account_code)
                >>> iban.formatted
                'DE89 3704 0044 0532 0130 00'

        Args:
            country_code (str): The ISO 3166 alpha-2 country code.
            bank_code (str): The country specific bank-code.
            account_code (str): The customer specific account-code.
            kwargs (str): Additional country specific fields.

        Raises:
            InvalidAccountCode: If the account code does not meet the national requirements.

        .. versionchanged:: 2020.08.3
            Added the `branch_code` parameter to allow the branch code (or sort code) to be
            specified independently.

        .. versionchanged:: 2021.05.2
            Added support for generating the country specific checksum of the BBAN for Belgian
            banks.
        """
        country_code = common.clean(country_code)
        return cls.from_bban(
            country_code,
            BBAN.from_components(
                country_code,
                bank_code=bank_code,
                branch_code=branch_code,
                account_code=account_code,
                **kwargs,
            ),
        )

    @classmethod
    def random(
        cls,
        country_code: str = "",
        random: Random | None = None,
        use_registry: bool = True,
        **values: str,
    ) -> IBAN:
        """Generate a random IBAN.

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
                    generated. This includes components with a wrong national check digit.
        Raises:
            GenerateRandomOverflowError: If no valid random value can be gerated after multiple
                                         tries.
        """
        country_code = common.clean(country_code)
        bban = BBAN.random(country_code, random=random, use_registry=use_registry, **values)
        return cls.from_bban(bban.country_code, bban)

    def validate(self, validate_bban: bool = False) -> bool:
        """Validate the structural integrity of this IBAN.

        This function will verify the country specific format as well as the Luhn checksum in the
        3rd and 4th position of the IBAN. If the `validate_bban` parameter is set to `True` it will
        also verify the correctness of the country specific checksum within the BBAN; for German
        banks the appropriate algorithm is picked based on the bank code. Countries for which no
        algorithm is registered cannot be verified: their check digits are accepted as they are and
        a :class:`.NationalChecksumNotVerified` warning reports that they were not checked.

        Note:
            You have to use the `allow_invalid` paramter when constructing the :class:`IBAN`-object
            to circumvent the implicit validation.

        Raises:
            InvalidStructure: If the IBAN contains invalid characters or the BBAN does not match the
                              country specific format.
            InvalidChecksumDigits: If the IBAN's checksum is invalid.
            InvalidBBANChecksum: If the country specific BBAN checksum is invalid.
            InvalidLength: If the length does not match the country specific specification.

        .. versionchanged:: 2021.05.1
            Added the `validate_bban` parameter that controls if the country specific checksum
            within the BBAN is also validated.
        """
        self._validate_characters()
        self._validate_length()
        self._validate_format()
        self._validate_iban_checksum()
        if validate_bban:
            self.bban.validate_national_checksum()
        return True

    def _validate_characters(self) -> None:
        # ``re.match`` only anchors the start, and ``[A-Z]*`` excludes the
        # digits that appear in most BBANs, so invalid characters after the
        # country/check-digit prefix slipped through. ``fullmatch`` over the
        # alphanumeric BBAN catches them.
        if not _IBAN_STRUCTURE_RE.fullmatch(self):
            raise exceptions.InvalidStructure(f"Invalid characters in IBAN {self!s}")

    def _validate_length(self) -> None:
        if self.spec.iban_length != len(self):
            raise exceptions.InvalidLength("Invalid IBAN length")

    def _validate_format(self) -> None:
        if not self.spec.regex.match(self.bban):
            raise exceptions.InvalidStructure(
                f"Invalid BBAN structure: '{self.bban}' doesn't match '{self.spec.bban_spec}'"
            )

    def _validate_iban_checksum(self) -> None:
        # Validating against the canonically computed check digits is stricter than a bare
        # ``self.numeric % 97 == 1`` test: the ISO 7064 mod-97-10 algorithm only ever yields
        # check digits in the range 02..98, whereas the raw mod-97 test additionally accepts the
        # aliases 00, 01 and 99 (which no genuine IBAN carries). A passing ``validate`` always
        # implies ``self.numeric % 97 == 1``, so the latter check is redundant.
        if not _iso7064_mod97_10.validate([self.bban, self.country_code], self.checksum_digits):
            raise exceptions.InvalidChecksumDigits("Invalid checksum digits")

    @property
    def is_valid(self) -> bool:
        """bool: Indicate if this is a valid IBAN.

        Note:
            You have to use the `allow_invalid` paramter when constructing the :class:`IBAN`-object
            to circumvent the implicit validation.

        Examples:
            >>> IBAN("AB1234567890", allow_invalid=True).is_valid
            False

        .. versionadded:: 2020.08.1
        """
        try:
            return self.validate()
        except exceptions.SchwiftyException:
            return False

    @property
    def numeric(self) -> int:
        """int: A numeric represenation of the IBAN."""
        return numerify(self.bban + self[:4])

    @property
    def formatted(self) -> str:
        """str: The IBAN formatted in blocks of 4 digits."""
        return " ".join(self[i : i + 4] for i in range(0, len(self), 4))

    @property
    def spec(self) -> IBANSpec:
        """IBANSpec: The country specific IBAN specification."""
        return registry.get_iban_spec(self.country_code)

    @property
    def bic(self) -> BIC | None:
        """BIC or None: The BIC associated to the IBAN's bank-code.

        If the bank code is not available in schwifty's registry ``None`` is returned.

        .. versionchanged:: 2020.08.1
            Returns ``None`` if no appropriate :class:`BIC` can be constructed.
        """
        return self.bban.bic

    @property
    def country(self) -> Data | None:
        """Country: The country this IBAN is registered in."""
        return countries.get(alpha_2=self.country_code)

    @property
    def in_sepa_zone(self) -> bool:
        """bool: Is the country in the Single Euro Payments Area (SEPA) zone.

        This tells whether the country takes part in SEPA, not the bank. Use :attr:`sepa_schemes`
        for the schemes that the bank takes part in.

        .. versionadded:: 2024.01.1
        """
        return self.spec.in_sepa_zone

    @property
    def sepa_schemes(self) -> frozenset[SEPAScheme]:
        """frozenset[SEPAScheme]: The SEPA schemes that the bank of this IBAN takes part in.

        These are the schemes of the BIC that :attr:`bic` returns, see :attr:`.BIC.sepa_schemes`.
        The set is empty if the bank code or its BIC is unknown, which means that the
        participation is unknown, not that the bank takes part in none. Unlike
        :attr:`in_sepa_zone`, which tells whether the country takes part in SEPA, this tells
        whether e.g. a direct debit can be collected from the account's bank.

        Examples:
            >>> from schwifty.domain import SEPAScheme
            >>> SEPAScheme.CORE_DIRECT_DEBIT in IBAN("DE89370400440532013000").sepa_schemes
            True

        .. versionadded:: 2026.11.2
        """
        return self.bban.sepa_schemes

    @property
    def is_aspirational(self) -> bool:
        """bool: Is the country's IBAN format reserved but not yet in the official IBAN registry.

        Aspirational IBANs are syntactically valid, but may be rejected by banking systems.

        .. versionadded:: 2026.10.1
        """
        return self.spec.aspirational

    @property
    def country_code(self) -> str:
        """str: ISO 3166 alpha-2 country code."""
        return self._get_slice(start=0, end=2)

    @property
    def checksum_digits(self) -> str:
        """str: Two digit checksum of the BBAN."""
        return self._get_slice(start=2, end=4)

    @property
    def national_checksum_digits(self) -> str:
        """str: National checksum digits.

        .. versionadded:: 2024.01.1
        """
        return self.bban.national_checksum_digits

    @property
    def bank_code(self) -> str:
        """str: The country specific bank-code."""
        return self.bban.bank_code

    @property
    def branch_code(self) -> str:
        """str: The branch-code of the bank if available."""
        return self.bban.branch_code

    @property
    def account_code(self) -> str:
        """str: The domestic account-code"""
        return self.bban.account_code

    @property
    def account_id(self) -> str:
        """str: Holder specific account identification.

        This is currently only available for Brazil.
        """
        return self.bban.account_id

    @property
    def account_type(self) -> str:
        """str: Account type specifier.

        This value is only available for Seychelles, Brazil and Bulgaria.
        """
        return self.bban.account_type

    @property
    def account_holder_id(self) -> str:
        """str: Account holder's national identification.

        This value is only available for Iceland.
        """
        return self.bban.account_holder_id

    @property
    def currency_code(self) -> str:
        """str: The account's currency code.

        This value is only available for Mauretania, Seychelles and Guatemala.
        """
        return self.bban.currency_code

    @property
    def bank(self) -> Bank | None:
        """Bank | None: The information of the bank related to the bank code as part of the BBAN"""
        return self.bban.bank

    @property
    def bank_name(self) -> str | None:
        """str or None: The name of the bank associated with the IBAN bank code.

        Examples:
            >>> IBAN("DE89370400440532013000").bank_name
            'Commerzbank'

        .. versionadded:: 2022.04.2
        """
        return self.bban.bank_name

    @property
    def bank_short_name(self) -> str | None:
        """str or None: The name of the bank associated with the IBAN bank code.

        Examples:
            >>> IBAN("DE89370400440532013000").bank_short_name
            'Commerzbank Köln'

        .. versionadded:: 2022.04.2
        """
        return self.bban.bank_short_name

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[Any], handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        from pydantic_core import core_schema

        return core_schema.lax_or_strict_schema(
            cls._get_pydantic_schema(allow_invalid=True),
            cls._get_pydantic_schema(allow_invalid=False),
            strict=True,
        )

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler(core_schema)
        json_schema = handler.resolve_ref_schema(json_schema)
        json_schema["title"] = "IBAN"
        return json_schema

    @classmethod
    def _get_pydantic_schema(
        cls,
        *,
        allow_invalid: bool = False,
    ) -> CoreSchema:
        from pydantic_core import core_schema

        return core_schema.no_info_wrap_validator_function(
            cls._get_pydantic_validate_func(allow_invalid=allow_invalid),
            core_schema.union_schema(
                [
                    core_schema.is_instance_schema(IBAN),
                    core_schema.no_info_plain_validator_function(IBAN),
                    core_schema.str_schema(max_length=34),
                ]
            ),
            serialization=core_schema.to_string_ser_schema(
                when_used="json-unless-none",
            ),
        )

    @classmethod
    def _get_pydantic_validate_func(
        cls,
        *,
        allow_invalid: bool = False,
    ) -> NoInfoWrapValidatorFunction:
        def validate(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
            from pydantic_core import PydanticCustomError

            try:
                iban = cls(value, allow_invalid=allow_invalid)
            except (exceptions.SchwiftyException, TypeError) as err:
                raise PydanticCustomError("iban_format", "{err}", {"err": str(err)}) from err
            return handler(iban)

        return validate
