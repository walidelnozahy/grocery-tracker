"""Which receipt was this on? Find a purchase from a product's barcode (e.g. for a return).

Usage:
    python scripts/find_receipt.py 012345678905         # the number under the product's barcode
    python scripts/find_receipt.py --text "paper towels"  # no barcode? search by words instead

How a barcode is matched, best first:
  1. BARCODE ON RECEIPT  - the receipt line printed this item code (leading zeros and a
                           dropped last "check digit" are allowed, since stores print it differently).
  2. SAME PRODUCT        - the barcode is saved on a product in products.json (or as a
                           store item number alias "#123456"), and you bought that product.
                           Used for stores that don't print barcodes on receipts.

For every match it prints the date, store, receipt id, line, how many you bought,
what you paid, and where the receipt photo is.
"""

import argparse
import re
import sys
from datetime import date

from common import Paths, codes_match, load_json, normalize_code, receipt_files


def purchases(paths):
    """Every receipt line (products only) together with its receipt."""
    for path in receipt_files(paths):
        receipt = load_json(path)
        for item in receipt["items"]:
            if item.get("product_key"):
                yield receipt, item


def products_with_code(code, products, aliases):
    """Product keys whose saved barcode or store item number matches `code`."""
    keys = set()
    for key, product in products.items():
        if any(codes_match(code, b) == "exact" for b in product.get("barcodes", [])):
            keys.add(key)
    for table in aliases.values():
        for text, key in table.items():
            if text.startswith("#") and codes_match(code, text[1:]) == "exact":
                keys.add(key)
    return keys


def find_by_code(code, paths):
    products = load_json(paths.products)
    aliases = load_json(paths.aliases)
    same_product = products_with_code(code, products, aliases)
    matches = []
    for receipt, item in purchases(paths):
        how = codes_match(code, item.get("item_code") or "")
        if how:
            matches.append((receipt, item, f"BARCODE ON RECEIPT ({how})"))
        elif item["product_key"] in same_product:
            matches.append((receipt, item, "SAME PRODUCT (receipt has no barcode for this line)"))
    return matches


def find_by_text(text, paths):
    products = load_json(paths.products)
    words = [w for w in re.split(r"[^a-z0-9]+", text.lower().replace("%", "pct")) if w]
    matches = []
    for receipt, item in purchases(paths):
        product = products.get(item["product_key"], {})
        haystack = " ".join([item["receipt_text"], item["product_key"],
                             product.get("name", ""), product.get("model") or ""]).lower()
        haystack = haystack.replace("%", "pct")
        if words and all(w in haystack for w in words):
            matches.append((receipt, item, "TEXT MATCH"))
    return matches


def describe(receipt, item, how, products, paths, today):
    product = products.get(item["product_key"], {})
    bought = date.fromisoformat(receipt["date"])
    days = (today - bought).days
    if item["unit_of_sale"] == "each":
        qty = f"{item['quantity']:g}"
    else:
        qty = f"{item['quantity']:g} {item['unit_of_sale']}"
    photo = receipt["image_path"]
    photo_note = "" if (paths.root / photo).exists() else "  (PHOTO NOT IN REPO)"
    lines = [
        f"* {how}",
        f"    Product:  {product.get('name') or item['product_key']}",
        f"    Bought:   {receipt['date']} {receipt['time']}  ({days} days ago)",
        f"    Store:    {receipt['store']['name']}",
        f"    Receipt:  {receipt['id']}  (line {item['line_no']}: {item['receipt_text']})",
        f"    Quantity: {qty}",
        f"    Paid:     ${item['price_paid']:.2f}"
        + (f"  (regular ${item['regular_price']:.2f}, on sale)" if item["on_sale"] else ""),
        f"    Code:     {item.get('item_code') or '(none printed)'}",
        f"    Photo:    {photo}{photo_note}",
    ]
    if item.get("needs_review") or item.get("confidence") == "low":
        lines.append(f"    Note:     not fully sure about this line: {item.get('review_note') or ''}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Find the receipt for a product by barcode or words.")
    parser.add_argument("code", nargs="?", help="number printed under the product's barcode")
    parser.add_argument("--text", help="search words instead of a barcode, e.g. 'paper towels'")
    parser.add_argument("--root", help="repository root (default: this repo)")
    parser.add_argument("--today", help="pretend today is YYYY-MM-DD (for tests)")
    args = parser.parse_args(argv)
    if not args.code and not args.text:
        parser.error("give a barcode number or --text WORDS")
    if args.code and len(normalize_code(args.code)) < 4:
        parser.error(f"'{args.code}' doesn't look like a barcode (need at least 4 digits)")

    paths = Paths(args.root)
    today = date.fromisoformat(args.today) if args.today else date.today()
    products = load_json(paths.products)

    matches = find_by_code(args.code, paths) if args.code else find_by_text(args.text, paths)
    searched = f"barcode {args.code}" if args.code else f"'{args.text}'"
    if not matches:
        print(f"No receipt found for {searched}.")
        if args.code:
            print("The receipt may not print barcodes for this store. Try --text with the product name.")
        return 1

    matches.sort(key=lambda m: (m[0]["date"], m[0]["time"]), reverse=True)  # newest first
    print(f"{len(matches)} purchase(s) found for {searched}, newest first:\n")
    for receipt, item, how in matches:
        print(describe(receipt, item, how, products, paths, today))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
