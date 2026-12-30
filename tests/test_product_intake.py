"""Offline tests for ASIN-first product project intake."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from adagent.product_intake import normalize_asin, validate_product_url, create_product_project


def test_normalizes_asin():
    assert normalize_asin(" b07nqpygyd ") == "B07NQPYGYD"


@pytest.mark.parametrize("value", ["", "B07NQPYGY", "B07NQPYGYD1", "B07-NQPYGYD", "not-an-asin"])
def test_rejects_invalid_asin(value):
    with pytest.raises(ValueError):
        normalize_asin(value)


def test_default_url_is_canonical():
    assert validate_product_url(None, "B07NQPYGYD") == "https://www.amazon.com/dp/B07NQPYGYD"


def test_accepts_matching_amazon_product_url():
    url = "https://www.amazon.com/gp/product/B07NQPYGYD?th=1"
    assert validate_product_url(url, "B07NQPYGYD") == url


@pytest.mark.parametrize("url", [
    "http://www.amazon.com/dp/B07NQPYGYD",
    "https://amzn.to/B07NQPYGYD",
    "https://example.com/dp/B07NQPYGYD",
    "https://www.amazon.com/",
])
def test_rejects_noncanonical_or_nonproduct_urls(url):
    with pytest.raises(ValueError):
        validate_product_url(url, "B07NQPYGYD")


def test_rejects_url_asin_mismatch():
    with pytest.raises(ValueError, match="does not match"):
        validate_product_url("https://www.amazon.com/dp/B000000000", "B07NQPYGYD")


def test_creates_project_without_overwriting(tmp_path):
    projects = tmp_path / "projects"
    template = projects / "_template"
    template.mkdir(parents=True)
    (template / "facts.yaml").write_text(
        'asin: B0XXXXXXXX\nproduct_name: ""\naffiliate_url: "https://amzn.to/XXXXXXX"\n',
        encoding="utf-8",
    )
    destination = create_product_project(
        "B07NQPYGYD",
        projects_dir=projects,
        template_dir=template,
    )
    facts = (destination / "facts.yaml").read_text(encoding="utf-8")
    worksheet = (destination / "research_sources.md").read_text(encoding="utf-8")
    assert "asin: B07NQPYGYD" in facts
    assert 'amazon_product_url: "https://www.amazon.com/dp/B07NQPYGYD"' in facts
    assert "B07NQPYGYD" in worksheet
    with pytest.raises(FileExistsError):
        create_product_project("B07NQPYGYD", projects_dir=projects, template_dir=template)
