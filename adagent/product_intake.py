"""ASIN-first local project intake without automated Amazon-page extraction."""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

from .common import ROOT

ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")
PRODUCT_ROUTE_RE = re.compile(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})(?:[/?]|$)", re.I)


def normalize_asin(value: str) -> str:
    asin = (value or "").strip().upper()
    if not ASIN_RE.fullmatch(asin):
        raise ValueError("Enter a valid 10-character Amazon ASIN.")
    return asin


def validate_product_url(url: str | None, asin: str) -> str:
    """Validate that an optional product URL points to the same Amazon.com ASIN."""
    asin = normalize_asin(asin)
    if not url:
        return f"https://www.amazon.com/dp/{asin}"
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (host == "amazon.com" or host.endswith(".amazon.com")):
        raise ValueError("Use a direct HTTPS Amazon.com product URL; short links and other domains are not accepted.")
    match = PRODUCT_ROUTE_RE.search(parsed.path)
    if not match:
        raise ValueError("The URL must contain a product route such as /dp/ASIN or /gp/product/ASIN.")
    if match.group(1).upper() != asin:
        raise ValueError(f"The URL contains ASIN {match.group(1).upper()}, which does not match the entered ASIN {asin}.")
    return url.strip()


def create_product_project(
    asin: str,
    product_url: str | None = None,
    *,
    projects_dir: Path | None = None,
    template_dir: Path | None = None,
) -> Path:
    """Copy the starter project and add an evidence worksheet; never fetch Amazon content."""
    asin = normalize_asin(asin)
    product_url = validate_product_url(product_url, asin)
    projects_dir = Path(projects_dir or (ROOT / "projects"))
    template_dir = Path(template_dir or (projects_dir / "_template"))
    destination = projects_dir / asin
    if destination.exists():
        raise FileExistsError(f"projects/{asin}/ already exists. Intake will not overwrite an existing project.")
    if not template_dir.is_dir():
        raise FileNotFoundError(f"Project template not found: {template_dir}")

    shutil.copytree(template_dir, destination)
    facts_path = destination / "facts.yaml"
    if not facts_path.is_file():
        shutil.rmtree(destination, ignore_errors=True)
        raise FileNotFoundError(f"Template is missing facts.yaml: {template_dir}")
    facts = facts_path.read_text(encoding="utf-8")
    facts = re.sub(r"(?m)^asin:.*$", f"asin: {asin}                 # must match the folder name", facts, count=1)
    if re.search(r"(?m)^amazon_product_url:", facts):
        facts = re.sub(r"(?m)^amazon_product_url:.*$", f'amazon_product_url: "{product_url}"', facts, count=1)
    else:
        facts = facts.replace(
            'affiliate_url: "https://amzn.to/XXXXXXX"',
            f'affiliate_url: "https://amzn.to/XXXXXXX"\namazon_product_url: "{product_url}"',
            1,
        )
    facts_path.write_text(facts, encoding="utf-8")
    (destination / "research_sources.md").write_text(
        f"""# Product research evidence — {asin}

Amazon product reference: {product_url}

This project was initialized from ASIN **{asin}**. The ASIN identifies the product; it does not verify specifications, features, compatibility, availability, or performance.

## Source rules

- Use manufacturer-owned product pages, manuals, official specification sheets, packaging you own, and your own genuine product testing.
- Keep manufacturer claims separate from your own observations.
- Record the exact model/variant and the date checked. A source about a similar model is not evidence for this ASIN.
- Do not use automated scraping, browser extraction, or data-mining to copy Amazon Program Content.
- Do not treat the Amazon product page as permission to download or reuse Amazon listing images, videos, customer reviews, star ratings, or other Program Content. Only place media in the assets folder when you have the right to use it.
- Do not invent hands-on experience. Leave hands_on_notes empty if you have not personally handled the product.

## Evidence log

Add one row for each material claim you plan to narrate. Copy verified facts into facts.yaml only after checking the source.

| Claim / specification | Exact model or variant | Source type | Source URL or file | Date checked | Notes |
|---|---|---|---|---|---|
| | | Manufacturer / manual / own test / supplied document | | | |

## Before script generation

- [ ] Product name and model match the ASIN you intend to promote.
- [ ] Every manufacturer claim has a source.
- [ ] Every specification has a source.
- [ ] Hands-on notes describe a real test you performed.
- [ ] All photos and clips in the assets folder are owned, licensed, or otherwise authorized for this use.
- [ ] affiliate_url is your own tagged Amazon Special Link.
""",
        encoding="utf-8",
    )
    return destination
