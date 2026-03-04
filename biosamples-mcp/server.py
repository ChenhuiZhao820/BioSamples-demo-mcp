"""
Demo MCP Server

A demonstration Model Context Protocol server built against the EMBL-EBI
BioSamples REST API. It exposes four tools that cover the two main workflows
of the target project: natural-language-assisted search and guided sample
submission with checklist validation.

Tools
-----
search_samples      Search the BioSamples database with text and structured filters.
get_sample          Retrieve the full metadata record for a known accession.
validate_sample     Validate a sample document against a BioSamples checklist.
list_checklists     List the checklists available in the BioSamples Schema Store.

Configuration
-------------
All endpoints are controlled by environment variables (see .env.example).
The server communicates with the public EMBL-EBI production API by default
and requires no authentication for read-only and validation operations.
"""

import json
import os
from typing import Dict, Optional

from mcp.server.fastmcp import FastMCP

from biosamples.client import (
    BioSamplesAPIError,
    BioSamplesClient,
    BioSamplesNotFoundError,
    extract_first_text,
    flatten_characteristics,
    parse_validation_errors,
)
from biosamples.filter_builder import build_filters

# ---------------------------------------------------------------------------
# Server initialisation
# ---------------------------------------------------------------------------

mcp = FastMCP(
    name="demo-mcp",
    instructions=(
        "This server provides programmatic access to the EMBL-EBI BioSamples "
        "database, which stores metadata about biological samples used in "
        "molecular biology experiments. "
        "Use search_samples to find samples by free text and structured "
        "attribute filters. "
        "Use get_sample to retrieve the complete metadata record for a single "
        "sample when you have its accession identifier. "
        "Use validate_sample to check whether a proposed sample document "
        "satisfies the requirements of a given checklist before submission. "
        "Use list_checklists to discover which checklists are available and "
        "what their accession identifiers are."
    ),
)

# Shared HTTP client. URLs are read from environment variables so that the
# server can target a local development instance without code changes.
_client = BioSamplesClient(
    api_url=os.environ.get("BIOSAMPLES_API_URL", "https://www.ebi.ac.uk/biosamples"),
    schema_store_url=os.environ.get(
        "BIOSAMPLES_SCHEMA_STORE_URL",
        "https://www.ebi.ac.uk/biosamples/schema/store",
    ),
    timeout=float(os.environ.get("BIOSAMPLES_TIMEOUT", "30")),
)

# The validate endpoint path can differ across deployments.
_VALIDATE_PATH = os.environ.get("BIOSAMPLES_VALIDATE_PATH", "/validate")


# ---------------------------------------------------------------------------
# Tool: search_samples
# ---------------------------------------------------------------------------


@mcp.tool()
def search_samples(
    text: Optional[str] = None,
    organism: Optional[str] = None,
    tissue: Optional[str] = None,
    sex: Optional[str] = None,
    collection_date_from: Optional[str] = None,
    collection_date_until: Optional[str] = None,
    page_size: int = 10,
) -> str:
    """
    Search the EMBL-EBI BioSamples database for samples matching the given
    criteria. Returns a JSON document containing a summary list of matching
    samples and the total hit count.

    At least one parameter must be provided. When both text and attribute
    filters are given the results satisfy all constraints simultaneously.

    The response includes a query_used field that shows the exact filter
    strings sent to the BioSamples API, which is useful for debugging or
    refining the search.

    Parameters
    ----------
    text:
        Free-text search term applied across all sample fields,
        e.g. "SARS-CoV-2 lung biopsy 2021".
    organism:
        Filter by organism name, e.g. "Homo sapiens" or "Mus musculus".
        Must match the value stored in the organism characteristic.
    tissue:
        Filter by tissue type, e.g. "liver" or "whole blood".
    sex:
        Filter by biological sex, e.g. "male" or "female".
    collection_date_from:
        Lower bound for the collection date, ISO 8601 format (YYYY-MM-DD),
        e.g. "2020-01-01".
    collection_date_until:
        Upper bound for the collection date, ISO 8601 format (YYYY-MM-DD),
        e.g. "2023-12-31".
    page_size:
        Number of results to return, between 1 and 20. Defaults to 10.
    """
    page_size = max(1, min(page_size, 20))

    filters = build_filters(
        organism=organism,
        tissue=tissue,
        sex=sex,
        collection_date_from=collection_date_from,
        collection_date_until=collection_date_until,
    )

    try:
        raw = _client.search_samples(text=text, filters=filters, page=0, size=page_size)
    except BioSamplesAPIError as exc:
        return json.dumps({"error": exc.message, "status_code": exc.status_code})
    except Exception as exc:
        return json.dumps({"error": str(exc)})

    embedded = raw.get("_embedded") or {}
    samples_raw = embedded.get("samples") or []
    page_info = raw.get("page") or {}

    summaries = []
    for s in samples_raw:
        chars = s.get("characteristics") or {}
        summaries.append(
            {
                "accession": s.get("accession"),
                "name": s.get("name"),
                "status": s.get("status"),
                "organism": extract_first_text(chars.get("organism") or []),
                "tissue": extract_first_text(chars.get("tissue") or []),
                "collection_date": extract_first_text(
                    chars.get("collection date") or chars.get("collection_date") or []
                ),
                "tax_id": s.get("taxId"),
            }
        )

    result = {
        "total_elements": page_info.get("totalElements", len(summaries)),
        "returned": len(summaries),
        "query_used": {
            "text": text,
            "filters": filters,
            "api_url": f"{_client.api_url}/samples",
        },
        "samples": summaries,
    }
    return json.dumps(result, indent=2)


# ---------------------------------------------------------------------------
# Tool: get_sample
# ---------------------------------------------------------------------------


@mcp.tool()
def get_sample(accession: str) -> str:
    """
    Retrieve the complete metadata record for a single BioSamples sample.

    Returns the full characteristics, relationships to other samples, external
    database references, and submission provenance fields. Use this tool when
    you already know the sample accession and need its detailed metadata.

    Parameters
    ----------
    accession:
        BioSamples accession identifier, e.g. "SAMEA7997243".
        Accessions always start with "SAM" followed by letters and digits.
    """
    accession = accession.strip()
    if not accession:
        return json.dumps({"error": "accession must not be empty"})

    try:
        raw = _client.get_sample(accession)
    except BioSamplesNotFoundError:
        return json.dumps(
            {"error": f"Sample {accession} was not found in BioSamples.", "accession": accession}
        )
    except BioSamplesAPIError as exc:
        return json.dumps({"error": exc.message, "status_code": exc.status_code})
    except Exception as exc:
        return json.dumps({"error": str(exc)})

    chars_raw = raw.get("characteristics") or {}
    result = {
        "accession": raw.get("accession"),
        "name": raw.get("name"),
        "tax_id": raw.get("taxId"),
        "status": raw.get("status"),
        "release_date": raw.get("releaseDate"),
        "update_date": raw.get("updateDate"),
        "submitted_via": raw.get("submittedVia"),
        "domain": raw.get("domain"),
        "characteristics": flatten_characteristics(chars_raw),
        "relationships": raw.get("relationships") or [],
        "external_references": [
            ref.get("url") for ref in (raw.get("externalReferences") or [])
        ],
    }
    return json.dumps(result, indent=2)


# ---------------------------------------------------------------------------
# Tool: validate_sample
# ---------------------------------------------------------------------------


@mcp.tool()
def validate_sample(
    name: str,
    characteristics: str,
    checklist: Optional[str] = None,
    release_date: Optional[str] = None,
) -> str:
    """
    Validate a proposed sample document against a BioSamples checklist.

    Constructs a BioSamples-format JSON document from the provided fields and
    submits it to the BioSamples validation endpoint. If validation fails, the
    response includes a structured list of errors identifying which fields are
    missing or do not satisfy the checklist requirements. This enables an
    iterative workflow where missing fields can be collected before submission.

    This endpoint does not require authentication.

    Parameters
    ----------
    name:
        Sample name, e.g. "HeLa cell line passage 5".
    characteristics:
        JSON object mapping attribute names to string values, for example:
        '{"organism": "Homo sapiens", "tissue": "cervix", "sex": "female"}'.
        All values must be strings. Ontology terms are resolved server-side.
    checklist:
        Checklist accession to validate against, e.g. "ERC000013".
        If omitted, the BioSamples default checklist (BSDC00001) is used.
        Use list_checklists to discover available options.
    release_date:
        Intended public release date in ISO 8601 format (YYYY-MM-DD).
        Defaults to "2000-01-01" for validation purposes.
    """
    # Parse the characteristics argument. Accepting a JSON string allows the
    # LLM to pass structured data as a single MCP tool argument.
    try:
        chars_dict: Dict[str, str] = json.loads(characteristics)
    except json.JSONDecodeError as exc:
        return json.dumps(
            {
                "valid": False,
                "error": (
                    f"The characteristics argument is not valid JSON: {exc}. "
                    "Provide a JSON object mapping attribute names to string values, "
                    'e.g. \'{"organism": "Homo sapiens", "tissue": "liver"}\'.'
                ),
            }
        )

    if not isinstance(chars_dict, dict):
        return json.dumps(
            {"valid": False, "error": "characteristics must be a JSON object, not a list or scalar."}
        )

    # Convert the flat key/value dict to BioSamples API format.
    # BioSamples represents each characteristic as a list of value objects:
    #   "organism": [{"text": "Homo sapiens"}]
    chars_formatted: Dict[str, list] = {
        key: [{"text": str(value)}] for key, value in chars_dict.items()
    }

    # Inject the checklist attribute so the server knows which schema to apply.
    if checklist:
        chars_formatted["checklist"] = [{"text": checklist}]

    payload = {
        "name": name,
        "release": f"{release_date or '2000-01-01'}T00:00:00Z",
        "characteristics": chars_formatted,
    }

    try:
        result = _client.validate_sample(payload, validate_path=_VALIDATE_PATH)
    except BioSamplesAPIError as exc:
        return json.dumps({"valid": False, "error": exc.message, "status_code": exc.status_code})
    except Exception as exc:
        return json.dumps({"valid": False, "error": str(exc)})

    if result.get("valid"):
        return json.dumps(
            {
                "valid": True,
                "checklist_used": checklist or "BSDC00001 (default)",
                "message": "The sample document passes checklist validation.",
                "submitted_payload": payload,
            },
            indent=2,
        )

    # Parse and surface structured errors to guide the submitter.
    error_text = result.get("error_text") or ""
    errors = parse_validation_errors(error_text)

    return json.dumps(
        {
            "valid": False,
            "checklist_used": checklist or "BSDC00001 (default)",
            "error_count": len(errors),
            "errors": errors,
            "guidance": (
                "Provide the missing or corrected fields and call validate_sample again. "
                "Use list_checklists to inspect the full requirements for this checklist."
            ),
        },
        indent=2,
    )


# ---------------------------------------------------------------------------
# Tool: list_checklists
# ---------------------------------------------------------------------------


@mcp.tool()
def list_checklists() -> str:
    """
    List the sample submission checklists available in the BioSamples Schema
    Store. Each checklist defines a set of required and optional attributes
    for a particular sample category or data archive.

    Returns a JSON document containing the accession and name of each
    checklist. Pass the accession to the checklist parameter of validate_sample
    to validate a sample against that checklist's requirements.

    No parameters are required.
    """
    try:
        raw = _client.list_checklists()
    except BioSamplesAPIError as exc:
        return json.dumps({"error": exc.message, "status_code": exc.status_code})
    except Exception as exc:
        return json.dumps({"error": str(exc)})

    embedded = raw.get("_embedded") or {}
    schemas = embedded.get("schemas") or []

    checklists = []
    for schema in schemas:
        accession = schema.get("accession") or ""
        name = schema.get("name") or schema.get("title") or accession
        description = schema.get("description") or ""
        entry: Dict[str, str] = {"accession": accession, "name": name}
        if description:
            entry["description"] = description
        checklists.append(entry)

    return json.dumps(
        {
            "total": len(checklists),
            "note": (
                "Pass a checklist accession as the checklist argument of "
                "validate_sample to check a sample against that checklist."
            ),
            "checklists": checklists,
        },
        indent=2,
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
