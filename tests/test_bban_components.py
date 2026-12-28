"""Tests for BBAN assembly from components and component access."""

from random import Random

import pytest

from schwifty import exceptions
from schwifty import IBAN
from schwifty.bban import BBAN
from schwifty.bban import compute_national_checksum
from schwifty.domain import Component


def test_from_components_pads_components_with_zeros() -> None:
    bban = BBAN.from_components("DE", bank_code="37040044", account_code="532013000")
    assert str(bban) == "370400440532013000"
    assert bban.account_code == "0532013000"


def test_from_components_splits_combined_bank_and_branch_code() -> None:
    # If the bank code is given together with the branch code (sort code),
    # the overlapping part is split into the branch code.
    bban = BBAN.from_components("GB", bank_code="NWBK601613", account_code="31926819")
    assert str(bban) == "NWBK60161331926819"
    assert bban.bank_code == "NWBK"
    assert bban.branch_code == "601613"


def test_from_components_splits_with_whitespace_branch_code() -> None:
    # A whitespace-only branch code is treated as omitted, so the combined
    # bank and branch code is still split.
    bban = BBAN.from_components(
        "GB",
        bank_code="NWBK601613",
        branch_code="   ",
        account_code="31926819",
    )
    assert bban.bank_code == "NWBK"
    assert bban.branch_code == "601613"


def test_from_components_does_not_overwrite_explicit_branch_code() -> None:
    # If a branch code is explicitly provided, an oversized bank code should not
    # be split into branch code and overwrite it; it should raise InvalidBankCode instead.
    with pytest.raises(exceptions.InvalidBankCode, match="Bank code exceeds maximum size 4"):
        BBAN.from_components(
            "GB",
            bank_code="NWBK601613",
            branch_code="999999",
            account_code="31926819",
        )


def test_from_components_rejects_matching_explicit_branch_code() -> None:
    # Passing an oversized bank code alongside an explicit branch code raises
    # InvalidBankCode even when the branch codes match.
    with pytest.raises(exceptions.InvalidBankCode, match="Bank code exceeds maximum size 4"):
        BBAN.from_components(
            "GB",
            bank_code="NWBK601613",
            branch_code="601613",
            account_code="31926819",
        )


def test_random_does_not_overwrite_explicit_branch_code() -> None:
    # Explicit branch code should not be replaced by the trailing part of a combined bank code.
    bban = BBAN.random("GB", bank_code="NWBK601613", branch_code="999999")
    assert bban.bank_code == "NWBK"
    assert bban.branch_code == "999999"


def test_random_splits_combined_bank_and_branch_code() -> None:
    bban = BBAN.random("GB", bank_code="NWBK601613")
    assert bban.bank_code == "NWBK"
    assert bban.branch_code == "601613"


def test_from_components_computes_national_checksum() -> None:
    bban = BBAN.from_components(
        "IT", bank_code="05428", branch_code="11101", account_code="000000123456"
    )
    assert str(bban) == "X0542811101000000123456"
    assert bban.national_checksum_digits == "X"

    bban = BBAN.from_components("BE", bank_code="539", account_code="0075470")
    assert str(bban) == "539007547034"
    assert bban.national_checksum_digits == "34"


def test_from_components_bank_code_too_long() -> None:
    with pytest.raises(exceptions.InvalidBankCode, match="Bank code exceeds maximum size 8"):
        BBAN.from_components("DE", bank_code="123456789", account_code="1")


def test_from_components_branch_code_too_long() -> None:
    with pytest.raises(exceptions.InvalidBranchCode, match="Branch code exceeds maximum size 5"):
        BBAN.from_components("IT", bank_code="12345", branch_code="123456", account_code="1")


def test_from_components_account_code_too_long() -> None:
    with pytest.raises(exceptions.InvalidAccountCode, match="Account code exceeds maximum size 10"):
        BBAN.from_components("DE", bank_code="12345678", account_code="12345678901")


@pytest.mark.parametrize(
    ("country_code", "components", "expected_exception", "match"),
    [
        (
            "SC",
            {"account_code": "12345", "currency_code": "USDD"},
            exceptions.InvalidStructure,
            "Currency code exceeds maximum size 3",
        ),
        (
            "BR",
            {"account_code": "12345", "account_type": "PP", "account_id": "1"},
            exceptions.InvalidAccountCode,
            "Account type exceeds maximum size 1",
        ),
        (
            "BR",
            {"account_code": "12345", "account_type": "P", "account_id": "12"},
            exceptions.InvalidAccountCode,
            "Account id exceeds maximum size 1",
        ),
        (
            "IS",
            {
                "bank_code": "0159",
                "branch_code": "26",
                "account_code": "007654",
                "account_holder_id": "55107303399",
            },
            exceptions.InvalidAccountCode,
            "Account holder id exceeds maximum size 10",
        ),
        (
            "BE",
            {"bank_code": "539", "account_code": "0075470", "national_checksum_digits": "345"},
            exceptions.InvalidStructure,
            "National checksum digits exceeds maximum size 2",
        ),
    ],
)
def test_from_components_extended_components_too_long(
    country_code: str,
    components: dict[str, str],
    expected_exception: type[Exception],
    match: str,
) -> None:
    with pytest.raises(expected_exception, match=match):
        BBAN.from_components(country_code, **components)


def test_from_components_unknown_country() -> None:
    with pytest.raises(exceptions.InvalidCountryCode, match="Unknown country-code 'XX'"):
        BBAN.from_components("XX", bank_code="1", account_code="1")


def test_generate_with_too_long_bank_code() -> None:
    with pytest.raises(exceptions.InvalidBankCode):
        IBAN.generate("DE", "012345678", "7000123456")


def test_compute_national_checksum_without_algorithm() -> None:
    # Countries without a registered default algorithm (and Germany, which
    # only registers named per-bank methods) yield an empty checksum.
    components = {
        Component.BANK_CODE: "NWBK",
        Component.BRANCH_CODE: "601613",
        Component.ACCOUNT_CODE: "31926819",
    }
    assert compute_national_checksum("GB", components) == ""
    assert compute_national_checksum("DE", components) == ""


def test_compute_national_checksum_belgium() -> None:
    components = {
        Component.BANK_CODE: "539",
        Component.BRANCH_CODE: "",
        Component.ACCOUNT_CODE: "0075470",
    }
    assert compute_national_checksum("BE", components) == "34"


def test_bban_exotic_components() -> None:
    bban = IBAN("BR9700360305000010009795493P1").bban
    assert bban.account_id == "1"
    assert bban.account_type == "P"
    assert IBAN("SC18SSCB11010000000000001497USD").bban.currency_code == "USD"
    holder = IBAN("IS140159260076545510730339").bban
    assert holder.account_holder_id == "5510730339"


def test_bban_random_with_seed_is_reproducible() -> None:
    first = BBAN.random("ES", random=Random(5))  # noqa: S311
    second = BBAN.random("ES", random=Random(5))  # noqa: S311
    assert first == second
    assert first.country_code == "ES"
    assert first.validate_national_checksum() is True


def test_from_components_rejects_unknown_component() -> None:
    # A misspelled component name must not be silently dropped, generating
    # a BBAN (and IBAN) for a different account than the caller asked for.
    with pytest.raises(exceptions.SchwiftyException, match="Unknown BBAN component 'acount_code'"):
        BBAN.from_components("DE", bank_code="37040044", acount_code="0532013000")


def test_generate_rejects_component_the_country_does_not_have() -> None:
    # German BBANs have no branch code, so passing one must not be ignored.
    with pytest.raises(
        exceptions.SchwiftyException, match="'branch_code' is not a BBAN component of DE"
    ):
        IBAN.generate("DE", "37040044", "0532013000", branch_code="123456")


def test_random_rejects_unknown_and_foreign_components() -> None:
    with pytest.raises(exceptions.SchwiftyException, match="Unknown BBAN component 'acount_code'"):
        BBAN.random("DE", acount_code="0532013000")
    with pytest.raises(
        exceptions.SchwiftyException, match="'branch_code' is not a BBAN component of DE"
    ):
        IBAN.random(country_code="DE", branch_code="123456")


def test_from_components_accepts_empty_foreign_component() -> None:
    # IBAN.generate() always passes branch_code, empty when not given.
    bban = BBAN.from_components(
        "DE", bank_code="37040044", branch_code="", account_code="0532013000"
    )
    assert str(bban) == "370400440532013000"
