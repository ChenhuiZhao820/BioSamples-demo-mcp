"""
Unit tests for biosamples.client.

Network calls are intercepted using pytest-httpx so these tests run fully
offline. Each test validates the request that the client constructs and the
response parsing logic.
"""

import json
import re

import pytest
import httpx
from pytest_httpx import HTTPXMock

from biosamples.client import (
    BioSamplesAPIError,
    BioSamplesClient,
    BioSamplesNotFoundError,
    extract_first_text,
    flatten_characteristics,
    parse_validation_errors,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

API_URL = "https://test.biosamples.example"
SCHEMA_STORE_URL = "https://test.schema.example"


@pytest.fixture()
def client() -> BioSamplesClient:
    return BioSamplesClient(api_url=API_URL, schema_store_url=SCHEMA_STORE_URL, timeout=5.0)


# ---------------------------------------------------------------------------
# BioSamplesClient.search_samples
# ---------------------------------------------------------------------------


class TestSearchSamples:
    def test_sends_correct_url(self, client: BioSamplesClient, httpx_mock: HTTPXMock):
        httpx_mock.add_response(
            url=re.compile(r".*/samples.*"),
            json={"_embedded": {"samples": []}, "page": {"totalElements": 0}},
        )
        client.search_samples(text="liver")
        requests = httpx_mock.get_requests()
        assert len(requests) == 1
        assert f"{API_URL}/samples" in str(requests[0].url)

    def test_text_param_included(self, client: BioSamplesClient, httpx_mock: HTTPXMock):
        httpx_mock.add_response(
            url=re.compile(r".*/samples.*"),
            json={"_embedded": {"samples": []}, "page": {"totalElements": 0}},
        )
        client.search_samples(text="kidney fibrosis")
        req = httpx_mock.get_requests()[0]
        url_str = str(req.url)
        assert (
            "kidney+fibrosis" in url_str
            or "kidney%20fibrosis" in url_str
            or "kidney fibrosis" in url_str
        )

    def test_filter_params_repeated(self, client: BioSamplesClient, httpx_mock: HTTPXMock):
        httpx_mock.add_response(
            url=re.compile(r".*/samples.*"),
            json={"_embedded": {"samples": []}, "page": {"totalElements": 0}},
        )
        filters = ["attr:organism:Homo sapiens", "attr:tissue:liver"]
        client.search_samples(filters=filters)
        req = httpx_mock.get_requests()[0]
        url_str = str(req.url)
        assert "filter=" in url_str

    def test_404_raises_not_found(self, client: BioSamplesClient, httpx_mock: HTTPXMock):
        # The real request URL includes query parameters, so match the path without anchoring.
        httpx_mock.add_response(url=re.compile(r".*/samples(\?.*)?$"), status_code=404)
        with pytest.raises(BioSamplesNotFoundError):
            client.search_samples()

    def test_500_raises_api_error(self, client: BioSamplesClient, httpx_mock: HTTPXMock):
        httpx_mock.add_response(
            url=re.compile(r".*/samples.*"), status_code=500, text="Internal Server Error"
        )
        with pytest.raises(BioSamplesAPIError) as exc_info:
            client.search_samples()
        assert exc_info.value.status_code == 500


# ---------------------------------------------------------------------------
# BioSamplesClient.get_sample
# ---------------------------------------------------------------------------


class TestGetSample:
    def test_correct_url(self, client: BioSamplesClient, httpx_mock: HTTPXMock):
        sample_json = {"accession": "SAMEA001", "name": "test", "characteristics": {}}
        httpx_mock.add_response(
            url=f"{API_URL}/samples/SAMEA001", json=sample_json
        )
        result = client.get_sample("SAMEA001")
        assert result["accession"] == "SAMEA001"

    def test_404_raises_not_found(self, client: BioSamplesClient, httpx_mock: HTTPXMock):
        httpx_mock.add_response(url=f"{API_URL}/samples/SAMEA999", status_code=404)
        with pytest.raises(BioSamplesNotFoundError):
            client.get_sample("SAMEA999")


# ---------------------------------------------------------------------------
# BioSamplesClient.validate_sample
# ---------------------------------------------------------------------------


class TestValidateSample:
    _payload = {"name": "test", "release": "2000-01-01T00:00:00Z", "characteristics": {}}

    def test_200_returns_valid(self, client: BioSamplesClient, httpx_mock: HTTPXMock):
        httpx_mock.add_response(
            url=re.compile(r".*/validate.*"), status_code=200, json={"accession": "SAMEA001"}
        )
        result = client.validate_sample(self._payload)
        assert result["valid"] is True

    def test_400_returns_invalid_with_error_text(
        self, client: BioSamplesClient, httpx_mock: HTTPXMock
    ):
        httpx_mock.add_response(
            url=re.compile(r".*/validate.*"),
            status_code=400,
            text='Sample validation failed: [{"dataPath":"/characteristics/organism","message":"required"}]',
        )
        result = client.validate_sample(self._payload)
        assert result["valid"] is False
        assert "error_text" in result

    def test_404_returns_informative_message(
        self, client: BioSamplesClient, httpx_mock: HTTPXMock
    ):
        httpx_mock.add_response(url=re.compile(r".*/validate.*"), status_code=404)
        result = client.validate_sample(self._payload)
        assert result["valid"] is False
        assert "not found" in result["error_text"].lower()


# ---------------------------------------------------------------------------
# Response parsing helpers
# ---------------------------------------------------------------------------


class TestExtractFirstText:
    def test_returns_text_of_first_entry(self):
        assert extract_first_text([{"text": "Homo sapiens"}]) == "Homo sapiens"

    def test_returns_none_for_empty_list(self):
        assert extract_first_text([]) is None

    def test_ignores_subsequent_entries(self):
        assert extract_first_text([{"text": "A"}, {"text": "B"}]) == "A"


class TestFlattenCharacteristics:
    def test_preserves_text(self):
        raw = {"organism": [{"text": "Homo sapiens"}]}
        result = flatten_characteristics(raw)
        assert result["organism"][0]["text"] == "Homo sapiens"

    def test_preserves_ontology_terms(self):
        raw = {
            "organism": [
                {
                    "text": "Homo sapiens",
                    "ontologyTerms": ["http://purl.obolibrary.org/obo/NCBITaxon_9606"],
                }
            ]
        }
        result = flatten_characteristics(raw)
        assert result["organism"][0]["ontologyTerms"] == [
            "http://purl.obolibrary.org/obo/NCBITaxon_9606"
        ]

    def test_preserves_unit(self):
        raw = {"age": [{"text": "42", "unit": "years"}]}
        result = flatten_characteristics(raw)
        assert result["age"][0]["unit"] == "years"

    def test_multiple_characteristics(self):
        raw = {
            "organism": [{"text": "Homo sapiens"}],
            "tissue": [{"text": "liver"}],
        }
        result = flatten_characteristics(raw)
        assert set(result.keys()) == {"organism", "tissue"}


class TestParseValidationErrors:
    def test_parses_embedded_json_array(self):
        error_text = (
            'Sample validation failed: '
            '[{"dataPath":"/characteristics/organism","message":"is a required property"}]'
        )
        errors = parse_validation_errors(error_text)
        assert len(errors) == 1
        assert errors[0]["field"] == "/characteristics/organism"
        assert "required" in errors[0]["message"]

    def test_multiple_errors(self):
        error_text = (
            '[{"dataPath":"/characteristics/organism","message":"required"},'
            '{"dataPath":"/characteristics/sex","message":"required"}]'
        )
        errors = parse_validation_errors(error_text)
        assert len(errors) == 2

    def test_fallback_on_plain_text(self):
        errors = parse_validation_errors("something went wrong")
        assert len(errors) == 1
        assert errors[0]["field"] == "unknown"
        assert errors[0]["message"] == "something went wrong"

    def test_empty_string_produces_single_entry(self):
        errors = parse_validation_errors("")
        assert len(errors) == 1

    def test_instance_path_field_variant(self):
        # Some JSON Schema validators use instancePath instead of dataPath.
        error_text = '[{"instancePath":"/characteristics/tissue","message":"required"}]'
        errors = parse_validation_errors(error_text)
        assert errors[0]["field"] == "/characteristics/tissue"
