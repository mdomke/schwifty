"""Tests for the shared helpers in :mod:`schwifty.common`."""

import copy
from typing import Any
from unittest.mock import ANY

import pytest

from schwifty import BBAN
from schwifty import BIC
from schwifty import IBAN
from schwifty.common import clean


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("DE89 3704", "DE893704"),
        ("a b\tc\nd", "ABCD"),
        ("  x  ", "X"),
        ("", ""),
        ("already", "ALREADY"),
        # Non-breaking spaces count as whitespace, too.
        ("a\u00a0b", "AB"),
        # ``clean`` upper-cases, which expands the German sharp s.
        ("straße", "STRASSE"),
    ],
)
def test_clean(raw: str, expected: str) -> None:
    assert clean(raw) == expected


def test_base_repr() -> None:
    assert repr(BIC("GENODEM1GLS")) == "<BIC=GENODEM1GLS>"


def test_base_equality_and_hash() -> None:
    bic = BIC("GENODEM1GLS")
    assert bic == "GENODEM1GLS"
    assert bic == BIC("GENODEM1GLS")
    assert bic != BIC("MARKDEF1100")
    assert bic != "MARKDEF1100"
    # The hash is the hash of the plain string value.
    assert hash(bic) == hash("GENODEM1GLS")


def test_base_ordering() -> None:
    assert BIC("AAAADE00") < BIC("GENODEM1GLS")
    assert BIC("AAAADE00") <= BIC("GENODEM1GLS")
    assert BIC("GENODEM1GLS") <= BIC("GENODEM1GLS")
    assert BIC("GENODEM1GLS") > BIC("AAAADE00")
    assert BIC("GENODEM1GLS") >= BIC("AAAADE00")
    assert BIC("GENODEM1GLS") >= BIC("GENODEM1GLS")
    assert sorted([BIC("MARKDEF1100"), BIC("AAAADE00")]) == [
        BIC("AAAADE00"),
        BIC("MARKDEF1100"),
    ]


def test_base_equality_with_non_strings() -> None:
    # Base subclasses str and must not coerce non-strings with str(other).
    # Previously ``bban == 370400440532013000`` and ``bban != 370400440532013000``
    # were both True, violating equality/hash consistency.
    bban = IBAN("DE89370400440532013000").bban
    numeric = 370400440532013000
    assert (bban == numeric) is False
    assert (bban != numeric) is True
    assert (numeric == bban) is False
    assert (numeric != bban) is True

    bic = BIC("12345678", allow_invalid=True)
    assert (bic == 12345678) is False
    assert (bic != 12345678) is True

    iban = IBAN("DE89370400440532013000")
    for other in (None, 123, object()):
        assert (iban == other) is False
        assert (iban != other) is True


@pytest.mark.parametrize(
    "code",
    [
        IBAN("DE89370400440532013000"),
        BIC("GENODEM1GLS"),
        BBAN("DE", "370400440532013000"),
    ],
)
def test_base_equality_delegates_to_reflected_method(code: object) -> None:
    # Returning NotImplemented for non-strings lets Python delegate to other.__eq__,
    # keeping equality symmetric and working with matchers such as unittest.mock.ANY.
    matcher = ANY
    assert (code == matcher) is True
    assert (matcher == code) is True
    assert (code != matcher) is False
    assert (matcher != code) is False
    assert {"code": code} == {"code": matcher}
    assert [code] == [matcher]


@pytest.mark.parametrize(
    "code",
    [
        IBAN("DE89370400440532013000"),
        BIC("GENODEM1GLS"),
        BBAN("DE", "370400440532013000"),
    ],
)
@pytest.mark.parametrize("other", [None, 123])
def test_base_ordering_with_non_strings_raises(code: Any, other: Any) -> None:
    with pytest.raises(TypeError):
        _ = code < other
    with pytest.raises(TypeError):
        _ = code <= other
    with pytest.raises(TypeError):
        _ = code > other
    with pytest.raises(TypeError):
        _ = code >= other
    with pytest.raises(TypeError):
        sorted([other, code])
    with pytest.raises(TypeError):
        sorted([code, other])


def test_base_compact_and_length() -> None:
    bic = BIC("GENODEM1GLS")
    assert bic.compact == "GENODEM1GLS"
    assert bic.length == len(bic) == 11


def test_base_get_slice() -> None:
    bic = BIC("GENODEM1GLS")
    assert bic._get_slice(0, 4) == "GENO"
    assert bic._get_slice(8) == "GLS"
    assert bic._get_slice(0, 11) == "GENODEM1GLS"


def test_base_get_slice_out_of_bounds_returns_empty() -> None:
    bic = BIC("GENODEM1GLS")
    # A start at or beyond the end yields an empty string instead of the
    # truncated slice a plain string would produce.
    assert bic._get_slice(11) == ""
    assert bic._get_slice(20) == ""
    # An end beyond the length also yields an empty string.
    assert bic._get_slice(0, 99) == ""


def test_base_deepcopy() -> None:
    bic = BIC("GENODEM1GLS")
    cloned = copy.deepcopy(bic)
    assert cloned == bic
    assert isinstance(cloned, BIC)
    assert cloned is not bic


def test_base_deepcopy_preserves_invalid_values() -> None:
    # Deep-copying must not re-validate, so an object created with
    # ``allow_invalid=True`` survives the round-trip.
    bic = BIC("GENOXXM1GLS", allow_invalid=True)
    cloned = copy.deepcopy(bic)
    assert str(cloned) == "GENOXXM1GLS"
    assert cloned.is_valid is False
