"""
HTTP client for the EMBL-EBI BioSamples REST API and Schema Store.

All public methods raise `BioSamplesAPIError` on non-successful HTTP responses
so that callers do not need to inspect status codes directly.

API reference: https://www.ebi.ac.uk/biosamples/docs/references/api
"""

import json
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx


# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

DEFAULT_API_URL = "https://www.ebi.ac.uk/biosamples"
DEFAULT_SCHEMA_STORE_URL = "https://www.ebi.ac.uk/biosamples/schema/store"
DEFAULT_TIMEOUT = 30.0

_HAL_JSON = "application/hal+json"
_APP_JSON = "application/json"


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class BioSamplesAPIError(Exception):
    """Raised when the BioSamples API returns a non-successful response."""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        self.message = message
        super().__init__(f"BioSamples API error {status_code}: {message}")


class BioSamplesNotFoundError(BioSamplesAPIError):
    """Raised when a requested resource does not exist (HTTP 404)."""

    def __init__(self, resource: str) -> None:
        super().__init__(404, f"Resource not found: {resource}")


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


class BioSamplesClient:
    """
    Synchronous HTTP client for the BioSamples REST API and Schema Store.

    Parameters
    ----------
    api_url:
        Base URL of the BioSamples REST API.
    schema_store_url:
        Base URL of the BioSamples Schema Store service.
    timeout:
        Request timeout in seconds.
    """

    def __init__(
        self,
        api_url: str = DEFAULT_API_URL,
        schema_store_url: str = DEFAULT_SCHEMA_STORE_URL,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.schema_store_url = schema_store_url.rstrip("/")
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    def search_samples(
        self,
        text: Optional[str] = None,
        filters: Optional[List[str]] = None,
        page: int = 0,
        size: int = 10,
    ) -> Dict[str, Any]:
        """
        Search for samples matching the given text and filter criteria.

        Returns the raw HAL+JSON response from the BioSamples API including
        the `_embedded.samples` array and `page` metadata.

        Parameters
        ----------
        text:
            Free-text search term.
        filters:
            List of BioSamples filter strings, e.g.
            ["attr:organism:Homo sapiens", "dt:collection_date:from=2020-01-01"].
        page:
            Zero-based page number.
        size:
            Number of results per page (BioSamples hard limit: 200).
        """
        params: List[Tuple[str, Any]] = [
            ("page", page),
            ("size", size),
        ]
        if text:
            params.append(("text", text))
        for f in filters or []:
            params.append(("filter", f))

        url = f"{self.api_url}/samples"
        return self._get(url, params=params, accept=_HAL_JSON)

    # ------------------------------------------------------------------
    # Fetch single sample
    # ------------------------------------------------------------------

    def get_sample(self, accession: str) -> Dict[str, Any]:
        """
        Retrieve the full metadata record for a single sample.

        Parameters
        ----------
        accession:
            BioSamples accession, e.g. "SAMEA7997243".
        """
        url = f"{self.api_url}/samples/{accession}"
        return self._get(url, accept=_HAL_JSON)

    # ------------------------------------------------------------------
    # Validate
    # ------------------------------------------------------------------

    def validate_sample(
        self,
        payload: Dict[str, Any],
        validate_path: str = "/validate",
    ) -> Dict[str, Any]:
        """
        Submit a sample JSON document to the BioSamples validation endpoint.

        Returns a dict with keys:
          - `valid` (bool)
          - `response` (dict)  -- present when valid is True
          - `error_text` (str) -- present when valid is False

        The validate endpoint does not require authentication.

        Parameters
        ----------
        payload:
            Sample document in BioSamples JSON format.
        validate_path:
            Path appended to `api_url` for the validate endpoint.
            Defaults to "/validate". Some deployments may use "/samples/validate".
        """
        url = f"{self.api_url}{validate_path}"
        headers = {
            "Content-Type": _APP_JSON,
            "Accept": _APP_JSON,
        }
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(url, json=payload, headers=headers)

        if response.status_code == 200:
            try:
                return {"valid": True, "response": response.json()}
            except Exception:
                return {"valid": True, "response": {}}

        if response.status_code == 400:
            return {"valid": False, "error_text": response.text}

        if response.status_code == 404:
            return {
                "valid": False,
                "error_text": (
                    f"Validation endpoint not found at {url}. "
                    "The server may require a different path. "
                    "Set BIOSAMPLES_VALIDATE_PATH to override."
                ),
            }

        raise BioSamplesAPIError(response.status_code, response.text[:500])

    # ------------------------------------------------------------------
    # Schema Store
    # ------------------------------------------------------------------

    def list_checklists(self) -> Dict[str, Any]:
        """
        Retrieve the list of available checklists from the Schema Store.

        Returns the raw HAL+JSON response from the Schema Store API containing
        a `_embedded.schemas` array.
        """
        url = f"{self.schema_store_url}/api/v2/schemas/list"
        return self._get(url, accept=_APP_JSON)

    def get_checklist_schema(self, checklist_id: str) -> Dict[str, Any]:
        """
        Retrieve the full JSON Schema definition for a specific checklist.

        Parameters
        ----------
        checklist_id:
            Checklist accession, e.g. "ERC000011".
        """
        url = f"{self.schema_store_url}/registry/schemas/{checklist_id}"
        return self._get(url, accept=_APP_JSON)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get(
        self,
        url: str,
        params: Optional[List[Tuple[str, Any]]] = None,
        accept: str = _APP_JSON,
    ) -> Dict[str, Any]:
        headers = {"Accept": accept}
        with httpx.Client(timeout=self.timeout) as client:
            response = client.get(url, params=params, headers=headers)

        if response.status_code == 404:
            raise BioSamplesNotFoundError(url)

        if not response.is_success:
            raise BioSamplesAPIError(response.status_code, response.text[:500])

        return response.json()


# ---------------------------------------------------------------------------
# Response parsing helpers (used by server.py)
# ---------------------------------------------------------------------------


def extract_first_text(term_list: List[Dict[str, Any]]) -> Optional[str]:
    """
    Return the `text` field of the first entry in a BioSamples characteristic
    list, or None if the list is empty.

    BioSamples encodes characteristic values as a list of objects:
        [{"text": "Homo sapiens", "ontologyTerms": [...]}]
    """
    if term_list:
        return term_list[0].get("text")
    return None


def flatten_characteristics(
    raw: Dict[str, List[Dict[str, Any]]]
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Convert BioSamples `characteristics` to a leaner representation that
    retains ontology terms and units while omitting HAL link fields.
    """
    result: Dict[str, Any] = {}
    for key, entries in raw.items():
        flat: List[Dict[str, Any]] = []
        for entry in entries:
            item: Dict[str, Any] = {"text": entry.get("text")}
            if entry.get("ontologyTerms"):
                item["ontologyTerms"] = entry["ontologyTerms"]
            if entry.get("unit"):
                item["unit"] = entry["unit"]
            flat.append(item)
        result[key] = flat
    return result


def parse_validation_errors(error_text: str) -> List[Dict[str, str]]:
    """
    Extract structured error objects from a BioSamples validation error string.

    The BioSamples API returns HTTP 400 with a plain-text body that may embed
    a JSON array of error objects. This function attempts to extract that array
    and normalise each entry to {"field": str, "message": str}. If extraction
    fails it returns a single entry carrying the raw text.
    """
    errors: List[Dict[str, str]] = []

    # Attempt to locate an embedded JSON array in the response body.
    match = re.search(r"\[.*\]", error_text, re.DOTALL)
    if match:
        try:
            raw_errors = json.loads(match.group())
            if isinstance(raw_errors, list):
                for e in raw_errors:
                    field = (
                        e.get("dataPath")
                        or e.get("path")
                        or e.get("instancePath")
                        or "unknown"
                    )
                    message = (
                        e.get("message")
                        or e.get("description")
                        or "validation error"
                    )
                    errors.append({"field": str(field), "message": str(message)})
                return errors
        except (json.JSONDecodeError, AttributeError):
            pass

    # Fallback: surface the raw text as a single error entry.
    errors.append({"field": "unknown", "message": error_text or "unknown validation error"})
    return errors
