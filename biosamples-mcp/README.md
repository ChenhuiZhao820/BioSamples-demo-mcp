# biosamples-mcp

A Model Context Protocol (MCP) server that exposes the EMBL-EBI BioSamples
database to LLM-based tools and agents. This is a demonstration prototype
developed as part of a GSoC proposal for the BioSamples project.

## Overview

BioSamples is the EMBL-EBI central repository for biological sample metadata.
This server wraps the public BioSamples REST API with four MCP tools that cover
the two main workflows described in the project idea:

| Tool | Workflow | Auth required |
|---|---|---|
| `search_samples` | Natural-language-assisted search | No |
| `get_sample` | Retrieve a single sample record | No |
| `validate_sample` | Guided submission (pre-flight check) | No |
| `list_checklists` | Discover available checklists | No |

All four tools are read-only or validation-only and work against the public
EBI production API without any credentials.

## Architecture

```
server.py                   MCP tool definitions (FastMCP)
biosamples/
  client.py                 HTTP client for BioSamples API and Schema Store
  filter_builder.py         Converts named parameters to BioSamples filter strings
tests/
  test_filter_builder.py    Offline unit tests for filter construction
  test_client.py            Mocked unit tests for HTTP client and response parsing
```

The key design decision surfaced by reading the BioSamples Java source is that
the filter syntax (`attr:<type>:<value>`, `dt:<field>:from=...`) is an internal
convention that must be reproduced exactly. `filter_builder.py` isolates this
knowledge in one place.

## Requirements

- Python 3.11 or later
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

## Installation

```bash
git clone https://github.com/your-username/biosamples-mcp
cd biosamples-mcp
uv sync
```

Or with pip:

```bash
pip install -e ".[dev]"
```

## Running the server

```bash
uv run python server.py
```

The server communicates over stdin/stdout using the MCP protocol. It is not
a web server and does not listen on a TCP port.

## Configuration

Copy `.env.example` to `.env` and adjust if needed. All settings have
sensible production defaults.

| Variable | Default | Description |
|---|---|---|
| `BIOSAMPLES_API_URL` | `https://www.ebi.ac.uk/biosamples` | BioSamples REST API base URL |
| `BIOSAMPLES_SCHEMA_STORE_URL` | `https://www.ebi.ac.uk/biosamples/schema/store` | Schema Store base URL |
| `BIOSAMPLES_VALIDATE_PATH` | `/validate` | Path to the validation endpoint |
| `BIOSAMPLES_TIMEOUT` | `30` | HTTP request timeout in seconds |

To target a local development instance of BioSamples:

```bash
export BIOSAMPLES_API_URL=http://localhost:8081/biosamples
export BIOSAMPLES_SCHEMA_STORE_URL=http://localhost:8085
uv run python server.py
```

## Connecting to Claude Desktop

Copy `claude_desktop_config.json.example` to your Claude Desktop config file
(`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS,
`%APPDATA%\Claude\claude_desktop_config.json` on Windows), update the `cwd`
path to the absolute path of this repository, and restart Claude Desktop.

## Running the tests

```bash
uv run pytest
```

The test suite is fully offline. Network calls are intercepted with
`pytest-httpx` so no internet connection is required.

## Tool reference

### search_samples

Search the BioSamples database. Converts structured parameters into
BioSamples filter strings and returns a summary of matching samples.

```
text                 Free-text search term
organism             Filter by organism, e.g. "Homo sapiens"
tissue               Filter by tissue, e.g. "liver"
sex                  Filter by biological sex, e.g. "male"
collection_date_from Lower date bound (YYYY-MM-DD)
collection_date_until Upper date bound (YYYY-MM-DD)
page_size            Number of results (1-20, default 10)
```

### get_sample

Retrieve the complete metadata record for a single sample by accession.

```
accession   BioSamples accession, e.g. "SAMEA7997243"
```

### validate_sample

Validate a proposed sample document against a BioSamples checklist.
Returns structured error objects that identify missing or invalid fields,
enabling iterative correction before submission.

```
name            Sample name
characteristics JSON object of attribute name/value pairs
checklist       Checklist accession, e.g. "ERC000013" (optional)
release_date    Intended public release date (optional)
```

### list_checklists

List all checklists available in the BioSamples Schema Store. Returns the
accession and name of each checklist.

## Relation to the full project

In the complete GSoC implementation this server would be extended with:

- An authenticated `submit_sample` tool (requires Webin JWT token)
- A `get_checklist_schema` tool that retrieves the full JSON Schema definition
  so the LLM can generate field-level guidance without a round-trip
- A two-phase validation approach: local JSON Schema pre-check followed by
  server-side validation, reducing unnecessary API calls
- Support for batch submission via the BioSamples v2 API
