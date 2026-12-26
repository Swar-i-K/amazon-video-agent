"""Regression tests for the shared facts.yaml contract.

Uses the six real Stainless Steel Trash Can ASINs and their existing metadata
shape. No synthetic product claims or hands-on notes are added.
"""
import sys
import tempfile
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adagent import project as P


PRODUCTS = [
    {
        "id": "B07B8GX69W", "label": "SONGMICS Trash Can", "brand": "SONGMICS",
        "affiliate_url": "https://link.amazon/B0epH3WEo", "capacity": "2 x 8 gallons (16 gallons total)",
        "features": ["Two separate removable inner buckets", "Foot pedal hands-free operation",
                     "Soft-close lid", "Powder-coated stainless steel body",
                     "Dimensions 23.2 x 14.4 x 25.6 inches"],
        "image_urls": {"url": "https://m.media-amazon.com/images/I/71oZdNN4u-L._AC_SL1500_.jpg",
                       "fallback_urls": ["https://m.media-amazon.com/images/I/818xz4o2V2L._AC_SL1500_.jpg"]},
        "verification_notes": "Two separate 8-gallon compartments, not one 16-gallon compartment.",
    },
    {
        "id": "B07PBV75T2", "label": "Amazon Basics MEDIUM Trash Can", "brand": "Amazon Basics",
        "affiliate_url": "https://link.amazon/B09adwjiD", "capacity": "7.9 gallons (30L)",
        "features": ["Brushed satin-nickel stainless steel", "Soft-close lid", "Foot pedal",
                     "Removable inner bucket", "Stay-open lid", "Dimensions 11.8 x 13.8 x 25 inches"],
        "image_urls": {"url": "https://m.media-amazon.com/images/I/41PweaM3+nL._SL1000_.jpg"},
        "verification_notes": "MEDIUM corresponds to 7.9 gallons (30L).",
    },
    {
        "id": "B09J9YZZ2N", "label": "EKO Madison 13.2 Gal Kitchen Step Trash Can", "brand": "EKO",
        "affiliate_url": "https://link.amazon/B05ravSjm", "capacity": "13.2 gallons (50L)",
        "features": ["Fingerprint-resistant brushed stainless steel", "Step pedal",
                     "Bi-force damper soft-open/close lid", "Stay-open lid lock",
                     "Raised removable inner bucket with handles"],
        "image_urls": {"url": "https://m.media-amazon.com/images/I/61LTHsucVcL._SL1500_.jpg"},
        "verification_notes": "Listing describes quiet-close lid and lid lock.",
    },
    {
        "id": "B0DHZS8NQ3", "label": "PayLessHere 13G Trash Can with Lid", "brand": "PayLessHere",
        "affiliate_url": "https://link.amazon/B09PkfjoH", "capacity": "13 gallons",
        "features": ["Stainless steel body", "Removable inner bucket",
                     "Foot pedal / hands-free operation", "Soft-close lid"],
        "image_urls": {"url": "https://m.media-amazon.com/images/I/51mHOhm6-QL._SL1500_.jpg"},
        "verification_notes": "Do not claim accessories or features not confirmed in the listing.",
    },
    {
        "id": "B0DHZN3PHM", "label": "BestMassage Stainless Steel Trash Can", "brand": "BestMassage",
        "affiliate_url": "https://link.amazon/B0dYp6Qww", "capacity": "13 gallons (50L)",
        "features": ["Stainless steel body", "Foot pedal", "Quiet-close lid",
                     "Dimensions 16 x 14 x 25 inches", "Silver finish"],
        "image_urls": {"url": "https://m.media-amazon.com/images/I/51W0akpwrGL._SL1500_.jpg"},
        "verification_notes": "Odor reduction and fingerprint/stain resistance are listing claims, not hands-on tested.",
    },
    {
        "id": "B0BTMZLMGD", "label": "SIMPLI-MAGIC 50 Liter Trash Can", "brand": "Simpli-Magic",
        "affiliate_url": "https://link.amazon/B07bDlzr8", "capacity": "13.2 gallons (50L)",
        "features": ["Stainless steel body", "Soft-close lid", "Foot pedal",
                     "Fingerprint-resistant finish", "Removable plastic liner",
                     "Stay-open lid lock", "Built-in odor-filter holder"],
        "image_urls": {"url": "https://m.media-amazon.com/images/I/611XBTjnUgL._SL1500_.jpg"},
        "verification_notes": "Odor-filter cartridge sold separately; trash bags sold separately.",
    },
]

CATEGORY = "Stainless steel kitchen trash cans"
AUDIENCE = ("Shoppers comparing kitchen trash cans by capacity, compartments, finish, "
            "lid mechanism and removable liner.")


def test_six_existing_product_metadata_normalizes_and_validates_in_order(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        project_dir = root / "projects" / "Stainless-Steel-Trash-Cans"
        project_dir.mkdir(parents=True)

        list_data = {
            "title": "Stainless Steel Trash Cans: Six Kitchen Bin Options Compared",
            "category": CATEGORY,
            "audience": AUDIENCE,
            "order": "ascending",
            "products": [],
        }
        for item in PRODUCTS:
            asin = item["id"]
            product_dir = root / "projects" / asin
            product_dir.mkdir(parents=True)
            product_facts = {
                "asin": asin,
                "name": item["label"],
                "brand": item["brand"],
                "product_url": f"https://www.amazon.com/dp/{asin}",
                "amazon_url": f"https://www.amazon.com/dp/{asin}",
                "affiliate_url": item["affiliate_url"],
                "capacity": item["capacity"],
                "features": item["features"],
                "image_urls": item["image_urls"],
                "primary_image": item["image_urls"]["url"],
                "research_source": "Amazon US listing via Firecrawl Alexandria",
                "research_date": "2026-12-27",
                "verification_notes": item["verification_notes"],
                "content_guardrails": [
                    "Listing claims are not hands-on testing.",
                    "Do not invent durability, odor-control, or performance claims.",
                    "Omit volatile price, rating, review count, and availability from evergreen narration.",
                ],
            }
            (product_dir / "facts.yaml").write_text(
                yaml.safe_dump(product_facts, sort_keys=False), encoding="utf-8"
            )
            list_data["products"].append({
                "id": asin,
                "label": item["label"],
                "brand": item["brand"],
                "affiliate_url": item["affiliate_url"],
                "capacity": item["capacity"],
                "image_urls": item["image_urls"],
            })

        (project_dir / "list.yaml").write_text(
            yaml.safe_dump(list_data, sort_keys=False), encoding="utf-8"
        )
        monkeypatch.setattr(P, "ROOT", root)
        project = P.load_project("Stainless-Steel-Trash-Cans")

        expected_order = [item["id"] for item in PRODUCTS]
        assert [sub.asin for sub in project.compare["products"]] == expected_order
        for original, sub in zip(PRODUCTS, project.compare["products"]):
            facts = sub.facts
            errors, _warnings = P.validate_facts(sub)
            assert errors == [], (sub.asin, errors)
            assert facts["product_name"] == original["label"]
            assert facts["brand"] == original["brand"]
            assert facts["category"] == CATEGORY
            assert facts["audience"] == AUDIENCE
            assert facts["affiliate_url"] == original["affiliate_url"]
            assert facts["specs"] == [f"Capacity: {original['capacity']}"]
            assert facts["manufacturer_claims"] == original["features"]
            # Original research metadata remains available after normalization.
            assert facts["name"] == original["label"]
            assert facts["capacity"] == original["capacity"]
            assert facts["features"] == original["features"]
            assert facts["product_url"].endswith(sub.asin)
            assert facts["research_source"] == "Amazon US listing via Firecrawl Alexandria"
            assert facts["content_guardrails"]
            # A valid schema must not require twelve facts or fabricated hands-on notes.
            assert "hands_on_notes" not in facts or facts["hands_on_notes"] == []
