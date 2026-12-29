import copy
import pickle
from contextlib import suppress
from random import Random

import pytest

from schwifty import BIC
from schwifty import IBAN
from schwifty import registry
from schwifty.bban import BBAN
from schwifty.domain import Bank
from schwifty.domain import BankStatus
from schwifty.domain import lookup_rank
from schwifty.domain import SEPAScheme
from schwifty.exceptions import GenerateRandomOverflowError
from schwifty.exceptions import InvalidAccountCode
from schwifty.exceptions import InvalidBBANChecksum
from schwifty.exceptions import InvalidStructure
from schwifty.exceptions import NationalChecksumNotVerified
from schwifty.exceptions import SchwiftyException


def test_validate_national_checksum() -> None:
    # A valid national checksum returns True (consistent with the "no checksum
    # algorithm" case), while an invalid one raises InvalidBBANChecksum.
    assert BBAN("BE", "539007547034").validate_national_checksum() is True
    assert BBAN("GB", "WEST12345698765432").validate_national_checksum() is True
    with pytest.raises(InvalidBBANChecksum):
        BBAN("BE", "539007547035").validate_national_checksum()

    # Bosnia and Herzegovina (BA) uses ISO 7064 mod 97-10; it was previously
    # registered under the wrong country code "BT" (#264), so the national
    # checksum was never validated.
    assert BBAN("BA", "1290079401028494").validate_national_checksum() is True
    with pytest.raises(InvalidBBANChecksum):
        BBAN("BA", "1290079401028400").validate_national_checksum()


def test_validate_national_checksum_kosovo() -> None:
    # The last two digits of a Kosovo BBAN are check digits computed with ISO 7064 mod 97-10,
    # like in the other former Yugoslav countries. They used to be read as part of the account
    # code, so they were never checked. Example taken from the Central Bank of Kosovo.
    bban = BBAN("XK", "1212012345678906")
    assert bban.bank_code == "12"
    assert bban.branch_code == "12"
    assert bban.account_code == "0123456789"
    assert bban.national_checksum_digits == "06"
    assert bban.validate_national_checksum() is True
    with pytest.raises(InvalidBBANChecksum):
        BBAN("XK", "1212012345678907").validate_national_checksum()
    with pytest.raises(InvalidBBANChecksum):
        IBAN.from_bban("XK", "1212012345678907", validate_bban=True)


def test_validate_croatian_national_checksum() -> None:
    # The 7th digit checks the bank code and the last digit checks the account code.
    assert BBAN("HR", "10010051863000160").validate_national_checksum() is True
    for corrupted in ("10010061863000160", "10010051863000161"):
        with pytest.raises(InvalidBBANChecksum):
            BBAN("HR", corrupted).validate_national_checksum()
        with pytest.raises(InvalidBBANChecksum):
            IBAN.from_bban("HR", corrupted, validate_bban=True)


@pytest.mark.parametrize("use_registry", [True, False])
def test_random_croatian_bban_has_valid_national_checksum(use_registry: bool) -> None:
    random = Random(42)  # noqa: S311
    for _ in range(50):
        bban = BBAN.random("HR", random=random, use_registry=use_registry)
        assert bban.validate_national_checksum() is True


def test_croatian_bban_with_letters_is_invalid() -> None:
    # The structure isn't checked before the national checksum, so int() must not see the letters.
    with pytest.raises(InvalidBBANChecksum):
        BBAN("HR", "10010A51863000160").validate_national_checksum()
    with pytest.raises(InvalidStructure):
        IBAN.generate("HR", bank_code="1001005", account_code="18630OO16O")


def test_random_croatian_bban_solves_what_is_not_pinned(monkeypatch: pytest.MonkeyPatch) -> None:
    # A single attempt has to be enough, since only the generated component needs a check digit.
    monkeypatch.setattr("schwifty.bban._MAX_RANDOM_ATTEMPTS", 1)
    for values in ({"bank_code": "1001005"}, {"account_code": "1863000160"}):
        for seed in range(50):
            bban = BBAN.random("HR", random=Random(seed), use_registry=False, **values)  # noqa: S311
            assert bban.validate_national_checksum() is True


def test_random_takes_pinned_components_as_they_are() -> None:
    # All values have a wrong check digit, which no attempt can repair. No other last digit would
    # make the Czech prefix valid either.
    bban = BBAN.random("HR", random=Random(42), use_registry=False, bank_code="1234567")  # noqa: S311
    assert bban.bank_code == "1234567"
    assert BBAN("HR", f"1001005{bban.account_code}").validate_national_checksum() is True
    bban = BBAN.random("HR", random=Random(42), use_registry=False, account_code="1863000161")  # noqa: S311
    assert bban.account_code == "1863000161"
    assert BBAN("HR", f"{bban.bank_code}1863000160").validate_national_checksum() is True
    bban = BBAN.random("HR", bank_code="1001005", account_code="1863000161")
    assert bban == "10010051863000161"
    assert BBAN.random("CZ", random=Random(42), branch_code="000060").branch_code == "000060"  # noqa: S311


@pytest.mark.parametrize(
    ("country_code", "values"),
    [
        ("CZ", {"branch_code": "19"}),
        ("HU", {"bank_code": "117"}),
        # The first digit of this account code only fits one in ten bank and branch codes.
        ("HU", {"account_code": "1000000047012000"}),
    ],
)
def test_random_with_pinned_component_has_valid_national_checksum(
    country_code: str, values: dict[str, str]
) -> None:
    for seed in range(50):
        bban = BBAN.random(country_code, random=Random(seed), use_registry=True, **values)  # noqa: S311
        assert bban.validate_national_checksum() is True


def test_validate_hungarian_national_checksum() -> None:
    # Corporate income tax account of the Hungarian tax authority. Its IBAN has two national
    # check digits: the 8th digit for the bank and branch code, the 24th for the account number.
    bban = BBAN("HU", "100320000107601900000000")
    assert bban.validate_national_checksum() is True
    for corrupted in ("100320010107601900000000", "100320000107601800000000"):
        with pytest.raises(InvalidBBANChecksum):
            BBAN("HU", corrupted).validate_national_checksum()
        with pytest.raises(InvalidBBANChecksum):
            IBAN.from_bban("HU", corrupted, validate_bban=True)


def test_generate_hungarian_national_checksum() -> None:
    bban = BBAN.from_components(
        "HU", bank_code="109", branch_code="1800", account_code="1000000047012000"
    )
    assert bban == "109180010000000470120008"


def test_random_hungarian_bban_has_valid_national_checksum() -> None:
    random = Random(42)  # noqa: S311
    for _ in range(50):
        assert BBAN.random("HU", random=random).validate_national_checksum() is True


@pytest.mark.parametrize("country_code", ["AL", "SE"])
def test_validate_national_checksum_reports_a_missing_algorithm(country_code: str) -> None:
    # Both countries declare a national check-digit field (AL: 7-8, SE: 19-20) but have no
    # algorithm registered for it, so their check digits were accepted without being looked
    # at (#310). A missing algorithm must not reject an otherwise valid BBAN, but the pass is
    # no longer silent.
    iban = IBAN.random(country_code=country_code, random=Random(42), use_registry=False)  # noqa: S311
    with pytest.warns(NationalChecksumNotVerified, match=country_code):
        assert iban.bban.validate_national_checksum() is True
    with pytest.warns(NationalChecksumNotVerified, match=country_code):
        assert iban.validate(validate_bban=True) is True
    with pytest.warns(NationalChecksumNotVerified, match=country_code):
        IBAN(str(iban), validate_bban=True)


@pytest.mark.filterwarnings("error")
def test_validate_national_checksum_without_declared_check_digits_is_silent() -> None:
    # Countries that declare no national check digits have nothing to verify, so there is
    # nothing to report either.
    assert BBAN("GB", "WEST12345698765432").validate_national_checksum() is True


@pytest.mark.filterwarnings("error")
def test_random_does_not_report_an_unverifiable_national_checksum() -> None:
    # Generating a random BBAN is not a validation request: it neither reports a checksum it
    # cannot verify nor exhausts its retries over it.
    bban = BBAN.random("SE", random=Random(42))  # noqa: S311
    assert bban.country_code == "SE"


def test_validate_german_national_checksum() -> None:
    # The per-bank German checksum method is selected via the bank's
    # ``checksum_algo`` field. Commerzbank (bank code 37040044) uses method 13,
    # whose check digit sits at account position 8. A matching account validates;
    # a corrupted check digit raises. This path was silently skipped while
    # ``checksum_algo`` was dropped during registry deserialization.
    assert BBAN("DE", "370400440532013000").validate_national_checksum() is True
    with pytest.raises(InvalidBBANChecksum):
        BBAN("DE", "370400440532013100").validate_national_checksum()


def test_bank_prefers_the_primary_registry_record() -> None:
    # A national registry lists one record per branch, so a bank code maps to
    # several entries and ``primary`` marks the institution's main record.
    # ``BBAN.bank`` returned the first match in file order instead, which made
    # ``IBAN.bank``/``IBAN.bank_name`` describe a different institution than
    # ``IBAN.bic`` does: for the Nord LB codes the branch record is listed before
    # the institution's own record.
    iban = IBAN.generate("DE", "29050000", "0000000000")
    assert iban.bic == "BRLADE22"
    assert iban.bank is not None
    assert iban.bank.bic == iban.bic
    assert iban.bank.primary is True
    assert iban.bank_short_name == "Nord LB Bremen"


def test_merged_bank_resolves_to_its_successor_under_a_new_bank_code() -> None:
    # Banco di Sicilia was absorbed by UniCredito Italiano (03135), which continued as UniCredit
    # under the bank code 02008. The register links the two codes only by their common tax code.
    bban = BBAN.from_components("IT", bank_code="01020", branch_code="00000", account_code="0" * 12)
    assert bban.bank is not None
    assert bban.bank.status is BankStatus.MERGED
    assert bban.bank.successor_bank_code == "03135"
    assert bban.bank.legacy_name == "BANCO DI SICILIA S.P.A."
    assert bban.bank.name == "UNICREDIT, SOCIETA' PER AZIONI"
    assert bban.bic == "UNCRITMM"


def bban_of(country_code: str, bank_code: str) -> BBAN:
    """Return a valid BBAN with ``bank_code``, whose account code doesn't matter."""
    try:
        return BBAN.from_components(country_code, bank_code=bank_code)
    except InvalidAccountCode:
        # With some bank codes, e.g. the Norwegian 0538, an account code of zeros has no valid
        # check digit.
        return BBAN.random(country_code, random=Random(0), bank_code=bank_code)  # noqa: S311


def test_bank_and_bic_describe_the_same_record_for_every_registered_bank_code() -> None:
    # ``BBAN.bank`` and ``BBAN.bic`` used to pick their record differently, by file order and
    # by the alphabet, so that e.g. the name of Revolut Bank UK came with the BIC of Revolut Ltd.
    disagree = []
    for country_code in registry.get_countries():
        for bank_code in sorted(
            {bank.bank_code for bank in registry.get_banks_by_country(country_code)}
        ):
            if not bank_code:
                continue
            bban = bban_of(country_code, bank_code)
            if (
                bban.bank is not None
                and bban.bank.bic
                and (bban.bic is None or bban.bic.canonical != BIC(bban.bank.bic).canonical)
            ):
                disagree.append((country_code, bank_code, bban.bank.bic, bban.bic))
    assert not disagree


def test_bank_prefers_the_best_ranked_record_of_every_registered_bank_code() -> None:
    # A bank code has to resolve to its best ranked record: an active one before a retired
    # one, and the primary one among those. ``BBAN.bank`` used to return whichever entry
    # happened to be read first.
    not_best = []
    for country_code in registry.get_countries():
        for bank_code in sorted(
            {bank.bank_code for bank in registry.get_banks_by_country(country_code)}
        ):
            entries = registry.get_banks_by_code(country_code, bank_code)
            if not bank_code:
                continue
            bban = bban_of(country_code, bank_code)
            best = max(map(lookup_rank, entries))
            if bban.bank is not None and lookup_rank(bban.bank) != best:
                not_best.append((country_code, bank_code, bban.bank.bic))
    assert not not_best


@pytest.mark.parametrize(
    "bank_code",
    [
        "37040044",  # Commerzbank, method 13
        "30022000",  # NRW.BANK, method 08
        "10070000",  # Deutsche Bank, method 63
        "20030000",  # UniCredit Bank - HypoVereinsbank, method 68
        "10080000",  # Commerzbank vorm. Dresdner Bank, method 76
        "70090100",  # Hausbank München, method 88
        "10020890",  # UniCredit Bank - HypoVereinsbank, method 99
        "50010517",  # ING-DiBa, method C1
        "13051042",  # Sparkasse Vorpommern auf Rügen, method C0
        "50324000",  # ABN AMRO Bank, Frankfurt Branch, method 31
        "35060386",  # Volksbank Rhein-Ruhr, method 40
        "25020600",  # Openbank Deutschland, method 41
        "66661454",  # VR Bank im Enzkreis -alt-, method 42
        "66690000",  # Volksbank Pforzheim -alt-, method 43
        "30060010",  # DZ BANK, method 44
        "50310400",  # Barclays Bank Ireland Frankfurt Branch, method 46
        "27290087",  # Volksbank Weserbergland -alt-, method 47
        "20190109",  # Volksbank Raiffeisenbank, method 48
        "40351060",  # Kreissparkasse Steinfurt, method 49
        "20090700",  # Edekabank, method 50
        "21352240",  # Sparkasse Holstein, method A7
        "56250030",  # Kreissparkasse Birkenfeld, method B2
        "25050000",  # Norddeutsche Landesbank, method 27
        "29050000",  # Norddeutsche Landesbank, method 29
        "66090800",  # BBBank, method B3
        "27020000",  # Volkswagen Bank, method D8
    ],
)
def test_validate_national_checksum_on_truncated_bban(bank_code: str) -> None:
    # A BBAN that is too short to carry the 10-digit German account code has to be
    # rejected with InvalidAccountCode, no matter which method the bank uses. The
    # methods that inspect the account code before delegating to the shared length
    # check let a raw ValueError or IndexError escape instead.
    with pytest.raises(InvalidAccountCode):
        BBAN("DE", f"{bank_code}05320").validate_national_checksum()


def test_validate_national_checksum_of_every_german_bank_does_not_crash() -> None:
    # The same invariant across all methods the German registry refers to: a truncated
    # BBAN is either rejected with a schwifty exception or carries no national checksum
    # at all, but no raw ValueError or IndexError may escape.
    for bank in registry.get_banks_by_country("DE"):
        with suppress(SchwiftyException):
            BBAN("DE", f"{bank.bank_code}05320").validate_national_checksum()


def test_dict_access_is_deprecated() -> None:
    # ``IBAN.bank`` / ``IBAN.spec`` (and their BBAN counterparts) used to return
    # dicts; subscription and ``.get()`` are kept working for backward
    # compatibility but now emit a DeprecationWarning in favour of attribute
    # access.
    bban = BBAN("DE", "370400440532013000")
    bank = bban.bank
    assert bank is not None
    with pytest.deprecated_call():
        assert bank["name"] == bank.name
    with pytest.deprecated_call():
        assert bank.get("checksum_algo") == bank.checksum_algo
    with pytest.deprecated_call():
        assert bban.spec["bban_length"] == bban.spec.bban_length


@pytest.mark.parametrize("country_code", ["DE", "ES", "GB", "FR", "PL"])
def test_random(country_code: str) -> None:
    n = 100
    bbans = {BBAN.random(country_code) for _ in range(n)}
    assert len(bbans) == n

    for bban in bbans:
        assert bban.bank is not None
        assert bban.country_code == country_code

    assert any(
        bban.bank is None
        for bban in (BBAN.random(country_code, use_registry=False) for _ in range(n))
    )


def test_random_national_checksum_overflow(monkeypatch: pytest.MonkeyPatch) -> None:
    # When no generated candidate ever satisfies the national checksum, random()
    # exhausts its retries and raises GenerateRandomOverflowError rather than
    # returning a BBAN with an invalid checksum.
    def always_invalid(self: BBAN) -> bool:
        raise InvalidBBANChecksum

    monkeypatch.setattr(BBAN, "validate_national_checksum", always_invalid)

    # Pin the bank ``random`` picks to one whose checksum method schwifty
    # implements. The validator is only consulted for those, so letting the
    # choice stay random made this test flaky: 54 of the 4922 German records name
    # a method we don't implement (e.g. "B8" or "C5"), and for those there is
    # nothing to retry and no overflow to raise.
    deutsche_bank = registry.get_banks_by_code("DE", "10070000")
    assert [bank.checksum_algo for bank in deutsche_bank] == ["63"]

    def only_deutsche_bank(country_code: str) -> list[Bank]:
        return deutsche_bank

    monkeypatch.setattr(registry, "get_banks_by_country", only_deutsche_bank)

    with pytest.raises(GenerateRandomOverflowError):
        BBAN.random("DE")


@pytest.mark.parametrize("use_registry", [True, False])
@pytest.mark.parametrize(
    ("bank_code", "checksum_algo"),
    [
        ("10070000", "63"),  # Deutsche Bank
        ("10110600", "17"),  # Quirin Privatbank
        ("50010517", "C1"),  # ING-DiBa
        ("13051042", "C0"),  # Sparkasse Vorpommern auf Rügen
        ("50324000", "31"),  # ABN AMRO Bank, Frankfurt Branch
        ("35060386", "40"),  # Volksbank Rhein-Ruhr
        ("25020600", "41"),  # Openbank Deutschland
        ("66661454", "42"),  # VR Bank im Enzkreis -alt-
        ("66690000", "43"),  # Volksbank Pforzheim -alt-
        ("30060010", "44"),  # DZ BANK
        ("50310400", "46"),  # Barclays Bank Ireland Frankfurt Branch
        ("27290087", "47"),  # Volksbank Weserbergland -alt-
        ("20190109", "48"),  # Volksbank Raiffeisenbank
        ("40351060", "49"),  # Kreissparkasse Steinfurt
        ("20090700", "50"),  # Edekabank
        ("21352240", "A7"),  # Sparkasse Holstein
        ("56250030", "B2"),  # Kreissparkasse Birkenfeld
        ("25050000", "27"),  # Norddeutsche Landesbank
        ("29050000", "29"),  # Norddeutsche Landesbank
        ("66090800", "B3"),  # BBBank
        ("27020000", "D8"),  # Volkswagen Bank
    ],
)
def test_random_with_bank_code_uses_the_banks_checksum_method(
    bank_code: str, checksum_algo: str, use_registry: bool
) -> None:
    # The result is validated against the checksum method of the requested bank, so the
    # check digit has to be solved for that method too. random() used the method of a
    # randomly picked bank instead (or none at all without the registry), and for methods
    # that rarely accept such an account code it ran out of retries and raised
    # GenerateRandomOverflowError for several of these seeds.
    assert {bank.checksum_algo for bank in registry.get_banks_by_code("DE", bank_code)} == {
        checksum_algo
    }
    for seed in range(50):
        bban = BBAN.random(
            "DE",
            random=Random(seed),  # noqa: S311
            use_registry=use_registry,
            bank_code=bank_code,
        )
        assert bban.bank_code == bank_code
        assert bban.validate_national_checksum() is True


@pytest.mark.parametrize("use_registry", [True, False])
@pytest.mark.parametrize(
    ("country_code", "values", "lookup_key"),
    [
        # Cut to the eight digits of the bank code field, so the result belongs to
        # Deutsche Bank (method 63).
        ("DE", {"bank_code": "100700001"}, "10070000"),
        # Slovenian banks are looked up by bank and branch code together.
        ("SI", {"bank_code": "01", "branch_code": "000"}, "01000"),
    ],
)
def test_random_with_bank_code_looks_up_the_bank_like_validation(
    monkeypatch: pytest.MonkeyPatch,
    country_code: str,
    values: dict[str, str],
    lookup_key: str,
    use_registry: bool,
) -> None:
    # The check digit has to be solved for the bank the result is validated against, so
    # random() has to look the bank up with the same key validation uses later.
    lookups: list[str] = []
    get_banks_by_code = registry.get_banks_by_code

    def record_lookup(country_code: str, bank_code: str) -> list[Bank]:
        lookups.append(bank_code)
        return get_banks_by_code(country_code, bank_code)

    monkeypatch.setattr(registry, "get_banks_by_code", record_lookup)

    for seed in range(20):
        bban = BBAN.random(
            country_code,
            random=Random(seed),  # noqa: S311
            use_registry=use_registry,
            **values,
        )
        assert bban.bank is not None
        assert bban.validate_national_checksum() is True
    assert set(lookups) == {lookup_key}


def test_pickle_roundtrip() -> None:
    bban = BBAN("CH", "04835012345678009")
    for proto in range(pickle.HIGHEST_PROTOCOL + 1):
        restored = pickle.loads(pickle.dumps(bban, protocol=proto))
        assert restored == bban
        assert restored.country_code == bban.country_code


def test_deepcopy() -> None:
    bban = BBAN("CH", "04835012345678009")
    bban_copy = copy.deepcopy(bban)
    assert bban_copy == bban
    assert bban_copy.country_code == bban.country_code
    assert id(bban_copy) != id(bban)


@pytest.mark.parametrize("country_code", ["AO", "GW", "IR", "KM", "MG", "MZ"])
def test_random_countries_without_positions(country_code: str) -> None:
    # These registry entries define a BBAN regex but no component positions.
    # random() must fall back to generating from the regex instead of
    # degenerating to an all-zero BBAN through from_components().
    iban = IBAN.random(country_code=country_code, random=Random(42), use_registry=False)  # noqa: S311
    assert iban.is_valid
    assert str(iban.bban) != "0" * len(iban.bban)


def test_from_components_unsupported_country() -> None:
    # Without component positions a BBAN cannot be assembled from components.
    # This raises the explicit "not supported" error rather than the misleading
    # "Bank code exceeds maximum size 0".
    with pytest.raises(SchwiftyException, match="BBAN generation for GW not supported"):
        BBAN.from_components("GW", bank_code="GW123", account_code="1234567890123456")


def test_sepa_schemes() -> None:
    bban = BBAN("NO", "86011117947")
    assert bban.bic == "DABANO22"
    assert bban.sepa_schemes == {
        SEPAScheme.CREDIT_TRANSFER,
        SEPAScheme.CORE_DIRECT_DEBIT,
        SEPAScheme.B2B_DIRECT_DEBIT,
    }
    assert BBAN("DE", "123456780000000001").sepa_schemes == frozenset()
