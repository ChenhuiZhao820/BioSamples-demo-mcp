"""
BioSamples API filter string construction.

The BioSamples search API accepts filter parameters as specially formatted
strings appended to the query as repeated `filter=` URL parameters. This
module provides functions that construct those strings from structured
Python arguments, insulating the rest of the codebase from the syntax.

Supported filter types (from the BioSamples Java source):

    Attribute filter  :  attr:<type>:<value>
    Date range filter :  dt:<field>:from=<ISO-date>&until=<ISO-date>
    Relation filter   :  rel:<type>:<target-accession>
    Domain filter     :  dom:<domain-name>

Examples
--------
    >>> build_attribute_filter("organism", "Homo sapiens")
    'attr:organism:Homo sapiens'

    >>> build_date_range_filter("collection_date", from_date="2020-01-01")
    'dt:collection_date:from=2020-01-01'

    >>> build_filters(organism="Mus musculus", tissue="brain")
    ['attr:organism:Mus musculus', 'attr:tissue:brain']
"""

from typing import List, Optional


def build_attribute_filter(attribute_type: str, value: str) -> str:
    """
    Return the filter string for matching samples whose characteristic
    `attribute_type` equals `value`.

    Parameters
    ----------
    attribute_type:
        The characteristic name as stored in BioSamples, e.g. "organism".
    value:
        The expected value for that characteristic, e.g. "Homo sapiens".
    """
    if not attribute_type or not value:
        raise ValueError("attribute_type and value must be non-empty strings")
    return f"attr:{attribute_type}:{value}"


def build_date_range_filter(
    field: str,
    from_date: Optional[str] = None,
    until_date: Optional[str] = None,
) -> Optional[str]:
    """
    Return the filter string for restricting results to a date range on `field`.

    At least one of `from_date` or `until_date` must be provided. Dates must
    be ISO 8601 date strings (YYYY-MM-DD).

    Returns None if both bounds are absent.

    Parameters
    ----------
    field:
        The date field to filter on, e.g. "collection_date" or "update".
    from_date:
        Lower bound (inclusive), e.g. "2020-01-01".
    until_date:
        Upper bound (inclusive), e.g. "2023-12-31".
    """
    if not from_date and not until_date:
        return None

    parts: List[str] = []
    if from_date:
        parts.append(f"from={from_date}")
    if until_date:
        parts.append(f"until={until_date}")

    return f"dt:{field}:{':'.join(parts)}"


def build_relation_filter(relation_type: str, target_accession: str) -> str:
    """
    Return the filter string for matching samples that have a relationship of
    `relation_type` pointing at `target_accession`.

    Parameters
    ----------
    relation_type:
        The relationship label, e.g. "derived from".
    target_accession:
        The accession of the related sample, e.g. "SAMEA12345".
    """
    if not relation_type or not target_accession:
        raise ValueError("relation_type and target_accession must be non-empty strings")
    return f"rel:{relation_type}:{target_accession}"


def build_filters(
    organism: Optional[str] = None,
    tissue: Optional[str] = None,
    sex: Optional[str] = None,
    collection_date_from: Optional[str] = None,
    collection_date_until: Optional[str] = None,
) -> List[str]:
    """
    Convert a structured set of search parameters into a list of BioSamples
    filter strings ready to be passed as repeated `filter=` URL parameters.

    Only parameters that are not None produce filter entries. The caller is
    responsible for passing the resulting list to the search endpoint.

    Parameters
    ----------
    organism:
        Organism name, e.g. "Homo sapiens".
    tissue:
        Tissue type, e.g. "liver".
    sex:
        Biological sex, e.g. "male" or "female".
    collection_date_from:
        Lower bound for collection date (ISO 8601, e.g. "2020-01-01").
    collection_date_until:
        Upper bound for collection date (ISO 8601, e.g. "2023-12-31").
    """
    filters: List[str] = []

    if organism:
        filters.append(build_attribute_filter("organism", organism))
    if tissue:
        filters.append(build_attribute_filter("tissue", tissue))
    if sex:
        filters.append(build_attribute_filter("sex", sex))

    date_filter = build_date_range_filter(
        "collection_date",
        from_date=collection_date_from,
        until_date=collection_date_until,
    )
    if date_filter:
        filters.append(date_filter)

    return filters
