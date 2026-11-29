"""Tests for scripts/find_receipt.py (barcode -> receipt) using the FAKE fixture receipts."""

import json

import find_receipt
import validate
from common import codes_match, load_json, normalize_code
from conftest import TODAY


def run(root, capsys, *args):
    code = find_receipt.main([*args, "--root", str(root), "--today", TODAY])
    return code, capsys.readouterr().out


def test_normalize_code_ignores_dashes_and_leading_zeros():
    assert normalize_code("0-12345-67890-5") == "12345678905"
    assert normalize_code("0012345678905") == "12345678905"


def test_codes_match():
    assert codes_match("012345678905", "012345678905") == "exact"
    assert codes_match("0012345678905", "12345678905") == "exact"           # EAN-13 vs UPC-A
    assert codes_match("012345678905", "01234567890") == "check digit dropped"
    assert codes_match("012345678905", "012345678912") is None
    assert codes_match("012345678905", "") is None
    assert codes_match("12", "12") is None                                  # too short to trust


def test_barcode_finds_receipt_even_without_check_digit(root, capsys):
    # The receipt printed 01234567890; the package barcode is 012345678905.
    code, out = run(root, capsys, "012345678905")
    assert code == 0
    assert "1 purchase(s) found" in out
    assert "BARCODE ON RECEIPT (check digit dropped)" in out
    assert "Milk, 2% reduced fat, half gallon (BrandX)" in out
    assert "2026-10-01 10:15  (39 days ago)" in out
    assert "FreshMart - Elm Street" in out
    assert "2026-10-01_freshmart_1015  (line 2: BRANDX 2% HALF GAL)" in out
    assert "Paid:     $2.50" in out
    assert "receipts/2026/2026-10-01_freshmart_1015.jpg  (PHOTO NOT IN REPO)" in out


def test_barcode_saved_on_product_finds_receipts_without_codes(root, capsys):
    code, out = run(root, capsys, "055566677788")
    assert code == 0
    assert "SAME PRODUCT" in out
    assert "2026-10-20_valuegrocer_1805" in out


def test_store_item_number_alias_finds_product(root, capsys):
    aliases_path = root / "data" / "aliases.json"
    aliases = load_json(aliases_path)
    aliases["valuegrocer"]["#445566"] = "peanut-butter-creamy-16oz-store-brand"
    aliases_path.write_text(json.dumps(aliases))
    code, out = run(root, capsys, "445566")
    assert code == 0
    assert "VG PB CREAMY 16OZ" in out


def test_unknown_barcode(root, capsys):
    code, out = run(root, capsys, "099999999999")
    assert code == 1
    assert "No receipt found" in out and "--text" in out


def test_text_search_newest_first(root, capsys):
    code, out = run(root, capsys, "--text", "2% milk gal")
    assert code == 0
    found = [line for line in out.splitlines() if line.strip().startswith("Receipt:")]
    assert len(found) == 4  # 3 gallons + 1 half gallon
    assert "valuegrocer" in found[0] and "cornerfoods" in found[-1]


def test_long_item_code_is_not_flagged_as_card_number(root, capsys):
    # The valuegrocer fixture has a 13-digit item_code; it must still validate.
    assert validate.main(["--root", str(root)]) == 0
    # ...but the same digits in the notes are still caught.
    path = root / "data" / "receipts" / "2026-10-20_valuegrocer_1805.json"
    receipt = load_json(path)
    receipt["notes"] = "0099887766554"
    path.write_text(json.dumps(receipt))
    assert validate.main(["--root", str(root)]) == 1
    assert "card number" in capsys.readouterr().out


def test_bad_product_barcode_is_an_error(root, capsys):
    path = root / "data" / "products.json"
    products = load_json(path)
    products["bananas"]["barcodes"] = ["12-34"]
    path.write_text(json.dumps(products))
    assert validate.main(["--root", str(root)]) == 1
    assert "barcodes must be a list" in capsys.readouterr().out
