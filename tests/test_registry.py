import pytest

from schwifty import BIC
from schwifty import IBAN
from schwifty import registry
from schwifty.checksum import algorithms
from schwifty.checksum.poland import DefaultAlgorithm
from schwifty.domain import Component


def test_validate_bics():
    for bank in registry.get_all_banks():
        if bank.bic:
            BIC(bank.bic, allow_invalid=False)


def test_validate_cz_encoding():
    names = [bank.name for bank in registry.get_banks_by_country("CZ")]
    assert "Komerční banka, a.s." in names
    assert "Československá obchodní banka, a. s." in names


def test_valid_national_checksum_pl():
    algo = DefaultAlgorithm()
    for bank in registry.get_banks_by_country("PL"):
        bank_code = bank.bank_code
        check_digit = bank_code[7]
        branch_code = bank_code[3:7]
        bank_code = bank_code[:3]

        assert algo.compute([bank_code, branch_code]) == check_digit


def test_bank_code_matches_spec():
    for country_code in registry.get_countries():
        spec = registry.get_iban_spec(country_code)
        start, end = spec.bban_length, 0
        for component in spec.bic_lookup_components or [Component.BANK_CODE]:
            pos = spec.positions[component]
            start = min(start, pos.start)
            end = max(end, pos.end)
        length = end - start
        for bank in registry.get_banks_by_country(country_code):
            bank_code = bank.bank_code
            if not bank_code:
                continue
            assert len(bank_code) == length


def test_registry_domain_queries():
    countries = registry.get_countries()
    assert "DE" in countries
    assert "FR" in countries

    de_spec = registry.get_iban_spec("DE")
    assert de_spec.bban_length == 18
    assert de_spec.regex is not None

    de_banks = registry.get_banks_by_country("DE")
    assert len(de_banks) > 0

    commerzbank_code = "37040044"
    matching_banks = registry.get_banks_by_code("DE", commerzbank_code)
    assert len(matching_banks) > 0
    assert any(bank.name == "Commerzbank" for bank in matching_banks)

    matching_bic_banks = registry.get_banks_by_bic("DEUTDEDB200")
    assert len(matching_bic_banks) > 0


def test_lookups_only_load_the_requested_country(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh = registry.Registry()
    monkeypatch.setattr(registry, "_default_registry", fresh)

    assert IBAN("DE89370400440532013000").bic == "COBADEFF"
    assert set(fresh._banks) == {"DE"}

    assert BIC("POFICHBEXXX").bank_names
    assert set(fresh._banks) == {"DE", "CH"}


def test_bic_lookup_is_limited_to_its_country() -> None:
    # The Swiss registry lists foreign-based banks such as Commerzbank, but their BICs are
    # only resolved through the registry of the country the BIC belongs to.
    assert any(
        (bank.bic or "").startswith("COBADE") for bank in registry.get_banks_by_country("CH")
    )
    assert all(bank.country_code == "DE" for bank in registry.get_banks_by_bic("COBADEFFXXX"))


@pytest.mark.parametrize("bank_code", ["138", "154", "529", "539", "900"])
def test_be_registry_skips_unassigned_bank_codes(bank_code: str) -> None:
    # The NBB list marks unassigned identification numbers as "VRIJ" or "Onbeschikbaar"
    # with a BIC of "N/A"; those are not banks.
    assert registry.get_banks_by_code("BE", bank_code) == []


# BKAUATWW is an 8-character BIC present in both the bank registry and the SCL directory.
_KNOWN_BIC = "BKAUATWW"
_UNKNOWN_BIC = "ZZZZZZZZ"


@pytest.mark.parametrize(
    "bic",
    [
        _KNOWN_BIC,
        _KNOWN_BIC.lower(),
        _KNOWN_BIC + "XXX",
        (_KNOWN_BIC + "XXX").lower(),
        BIC(_KNOWN_BIC).formatted,
        BIC(_KNOWN_BIC + "XXX").formatted.lower(),
    ],
)
def test_bic_helpers_normalize_case_spacing_and_branch(bic: str) -> None:
    expected_banks = registry.get_banks_by_bic(_KNOWN_BIC)
    expected_schemes = registry.get_sepa_schemes(_KNOWN_BIC)
    assert expected_banks
    assert expected_schemes is not None
    assert registry.get_banks_by_bic(bic) == expected_banks
    assert registry.get_sepa_schemes(bic) == expected_schemes


@pytest.mark.parametrize(
    "bic",
    [_UNKNOWN_BIC, _UNKNOWN_BIC.lower(), _UNKNOWN_BIC + "XXX", (_UNKNOWN_BIC + "XXX").lower()],
)
def test_bic_helpers_unknown_bic(bic: str) -> None:
    assert registry.get_banks_by_bic(bic) == []
    assert registry.get_sepa_schemes(bic) is None


def test_checksum_methods_of_banks_are_implemented() -> None:
    # A bank whose checksum method isn't implemented has its account codes accepted unchecked,
    # so a registry update that introduces a new method must fail here.
    unimplemented = {
        f"{bank.country_code}:{bank.checksum_algo}"
        for bank in registry.get_all_banks()
        if bank.checksum_algo != "default"
        and f"{bank.country_code}:{bank.checksum_algo}" not in algorithms
    }
    assert unimplemented == set()
