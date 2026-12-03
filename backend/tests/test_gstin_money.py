import json

import pytest

from app import gstin
from app.config import SEED_DIR
from app.money import D, inr


@pytest.mark.parametrize("g", ["27AAPFU0939F1ZV", "29AAGCB7383J1Z4", "06AAJCA3412K1ZU", "27aapfu0939f1zv",
                               "27 AAPFU 0939 F1ZV"])
def test_known_valid(g):
    assert gstin.is_valid(g)


@pytest.mark.parametrize("g", ["27AAPFU0939F1ZX",  # wrong check digit
                               "27AAPFU0939F1Z",  # 14 chars
                               "2AAAPFU0939F1ZV",  # bad state code shape
                               "27AAPFU0939F0ZV",  # entity number 0 not allowed
                               "27AAPFU0939F1YV",  # 14th char must be Z
                               "", None])
def test_known_invalid(g):
    assert not gstin.is_valid(g)


def test_every_seed_gstin_is_valid():
    vendors = json.loads((SEED_DIR / "vendors.json").read_text(encoding="utf-8"))
    buyer = json.loads((SEED_DIR / "buyer.json").read_text(encoding="utf-8"))
    assert gstin.is_valid(buyer["gstin"])
    for v in vendors:
        assert gstin.is_valid(v["gstin"]), v["id"]
        assert v["gstin"][2:12] == v["pan"]
        assert v["gstin"][:2] == v["state_code"]


def test_make_produces_valid():
    assert gstin.is_valid(gstin.make("33", "ABMPK2219R"))


def test_explain_invalid_mentions_check_digit():
    assert "check-digit" in gstin.explain_invalid("27AAPFU0939F1ZX")


@pytest.mark.parametrize("v,s", [("180776", "₹1,80,776.00"), ("999.5", "₹999.50"), ("12345678.9", "₹1,23,45,678.90"),
                                 ("0", "₹0.00"), ("-4500", "-₹4,500.00"), ("100000", "₹1,00,000.00")])
def test_inr(v, s):
    assert inr(v) == s


def test_decimal_parsing_never_floats():
    assert D("1,23,456.005") == D("123456.01")  # ROUND_HALF_UP
    assert D(0.1 + 0.2) == D("0.30")
