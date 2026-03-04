"""
Unit tests for biosamples.filter_builder.

These tests are fully offline and require no network access. They verify
that the filter string syntax matches what the BioSamples Java source
expects (attr:<type>:<value>, dt:<field>:from=...:until=..., etc.).
"""

import pytest

from biosamples.filter_builder import (
    build_attribute_filter,
    build_date_range_filter,
    build_filters,
    build_relation_filter,
)


# ---------------------------------------------------------------------------
# build_attribute_filter
# ---------------------------------------------------------------------------


class TestBuildAttributeFilter:
    def test_basic(self):
        result = build_attribute_filter("organism", "Homo sapiens")
        assert result == "attr:organism:Homo sapiens"

    def test_multiword_value(self):
        result = build_attribute_filter("tissue", "whole blood")
        assert result == "attr:tissue:whole blood"

    def test_key_with_space(self):
        result = build_attribute_filter("collection date", "2023")
        assert result == "attr:collection date:2023"

    def test_empty_type_raises(self):
        with pytest.raises(ValueError, match="non-empty"):
            build_attribute_filter("", "value")

    def test_empty_value_raises(self):
        with pytest.raises(ValueError, match="non-empty"):
            build_attribute_filter("organism", "")


# ---------------------------------------------------------------------------
# build_date_range_filter
# ---------------------------------------------------------------------------


class TestBuildDateRangeFilter:
    def test_from_only(self):
        result = build_date_range_filter("collection_date", from_date="2020-01-01")
        assert result == "dt:collection_date:from=2020-01-01"

    def test_until_only(self):
        result = build_date_range_filter("update", until_date="2023-12-31")
        assert result == "dt:update:until=2023-12-31"

    def test_from_and_until(self):
        result = build_date_range_filter(
            "collection_date", from_date="2020-01-01", until_date="2023-12-31"
        )
        assert result == "dt:collection_date:from=2020-01-01:until=2023-12-31"

    def test_no_dates_returns_none(self):
        result = build_date_range_filter("collection_date")
        assert result is None

    def test_both_none_returns_none(self):
        result = build_date_range_filter("collection_date", from_date=None, until_date=None)
        assert result is None


# ---------------------------------------------------------------------------
# build_relation_filter
# ---------------------------------------------------------------------------


class TestBuildRelationFilter:
    def test_basic(self):
        result = build_relation_filter("derived from", "SAMEA12345")
        assert result == "rel:derived from:SAMEA12345"

    def test_empty_type_raises(self):
        with pytest.raises(ValueError, match="non-empty"):
            build_relation_filter("", "SAMEA12345")

    def test_empty_target_raises(self):
        with pytest.raises(ValueError, match="non-empty"):
            build_relation_filter("derived from", "")


# ---------------------------------------------------------------------------
# build_filters (integration of individual builders)
# ---------------------------------------------------------------------------


class TestBuildFilters:
    def test_empty_returns_empty_list(self):
        result = build_filters()
        assert result == []

    def test_organism_only(self):
        result = build_filters(organism="Homo sapiens")
        assert result == ["attr:organism:Homo sapiens"]

    def test_organism_and_tissue(self):
        result = build_filters(organism="Mus musculus", tissue="brain")
        assert "attr:organism:Mus musculus" in result
        assert "attr:tissue:brain" in result
        assert len(result) == 2

    def test_all_attribute_filters(self):
        result = build_filters(
            organism="Homo sapiens",
            tissue="liver",
            sex="female",
        )
        assert len(result) == 3
        assert "attr:organism:Homo sapiens" in result
        assert "attr:tissue:liver" in result
        assert "attr:sex:female" in result

    def test_date_range_filter_included(self):
        result = build_filters(
            organism="Homo sapiens",
            collection_date_from="2020-01-01",
            collection_date_until="2022-12-31",
        )
        assert any("dt:collection_date" in f for f in result)
        assert any("from=2020-01-01" in f for f in result)
        assert any("until=2022-12-31" in f for f in result)

    def test_date_range_without_organism(self):
        result = build_filters(collection_date_from="2021-06-01")
        assert len(result) == 1
        assert result[0] == "dt:collection_date:from=2021-06-01"

    def test_filter_order_is_attributes_then_date(self):
        result = build_filters(
            organism="Homo sapiens",
            tissue="lung",
            collection_date_from="2020-01-01",
        )
        # Attribute filters appear before date filters.
        attr_indices = [i for i, f in enumerate(result) if f.startswith("attr:")]
        date_indices = [i for i, f in enumerate(result) if f.startswith("dt:")]
        assert max(attr_indices) < min(date_indices)
