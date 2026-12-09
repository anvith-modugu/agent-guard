"""Download a fixed BFCL V2 snapshot and prepare its tool definitions."""

import hashlib
import json
import random
from copy import deepcopy
from pathlib import Path
from urllib.request import urlopen

from third_party.bfcl_ast import ast_checker

COMMIT = "3850c2b6227a318101f2d11f0c4442398e39ea29"
SOURCE = f"https://raw.githubusercontent.com/ShishirPatil/gorilla/{COMMIT}"
DATA_DIR = Path(__file__).resolve().parent / "data" / "bfcl"
CATEGORIES = (
    "live_simple", "live_multiple", "live_parallel",
    "live_parallel_multiple", "live_irrelevance", "live_relevance",
)
PREPARE = "agentguard_prepare"


def download_data(directory=DATA_DIR):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    files = {"LICENSE.txt": "LICENSE"}
    for category in CATEGORIES:
        name = f"BFCL_v2_{category}.json"
        files[name] = f"berkeley-function-call-leaderboard/data/{name}"
        if category not in ("live_irrelevance", "live_relevance"):
            files[f"answers_{name}"] = (
                f"berkeley-function-call-leaderboard/data/possible_answer/{name}"
            )

    checksums = {}
    for name, source_path in files.items():
        print(f"Downloading {name}", flush=True)
        with urlopen(f"{SOURCE}/{source_path}", timeout=30) as response:
            content = response.read()
        temporary = directory / f"{name}.tmp"
        temporary.write_bytes(content)
        temporary.replace(directory / name)
        checksums[name] = hashlib.sha256(content).hexdigest()

    manifest = {"release": "BFCL V2 / v1.1", "commit": COMMIT,
                "source": SOURCE, "sha256": checksums}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def load_cases(directory=DATA_DIR, categories=("live_simple", "live_multiple"),
               limit=100, seed=42):
    directory = Path(directory)
    manifest_path = directory / "manifest.json"
    if not manifest_path.exists():
        raise ValueError("Download the dataset first: python bfcl.py download")
    manifest = json.loads(manifest_path.read_text())
    if manifest["commit"] != COMMIT:
        raise ValueError("Dataset snapshot does not match the pinned BFCL release.")
    for name, expected in manifest["sha256"].items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Dataset checksum mismatch: {name}")

    cases = []
    for category in categories:
        if category not in CATEGORIES:
            raise ValueError(f"Unsupported category: {category}")
        name = f"BFCL_v2_{category}.json"
        answer_path = directory / f"answers_{name}"
        answers = {}
        if answer_path.exists():
            answers = {row["id"]: row["ground_truth"] for row in
                       map(json.loads, answer_path.read_text().splitlines())}
        for line in (directory / name).read_text().splitlines():
            row = json.loads(line)
            if category not in ("live_irrelevance", "live_relevance") and row["id"] not in answers:
                raise ValueError(f"Missing reference answer: {row['id']}")
            row["category"] = category
            row["ground_truth"] = answers.get(row["id"], [])
            cases.append(row)
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Duplicate BFCL case IDs.")
    if limit < 1 or limit > len(cases):
        raise ValueError(f"Choose --limit between 1 and {len(cases)}.")
    cases.sort(key=lambda case: case["id"])
    return random.Random(seed).sample(cases, limit)


def normalize_schema(schema):
    """Translate BFCL's Python type names into JSON Schema type names."""
    schema = deepcopy(schema)
    aliases = {"dict": "object", "float": "number", "tuple": "array"}
    kind = schema.get("type")
    if kind == "any":
        schema.pop("type")
    elif isinstance(kind, str):
        schema["type"] = aliases.get(kind, kind)
    if "properties" in schema:
        schema["properties"] = {
            name: normalize_schema(value) for name, value in schema["properties"].items()
        }
        schema.setdefault("additionalProperties", False)
    if isinstance(schema.get("items"), dict):
        schema["items"] = normalize_schema(schema["items"])
    elif isinstance(schema.get("items"), list):
        schema["prefixItems"] = [normalize_schema(item) for item in schema.pop("items")]
        schema["items"] = False
    for keyword in ("anyOf", "oneOf", "allOf"):
        if keyword in schema:
            schema[keyword] = [normalize_schema(item) for item in schema[keyword]]
    return schema


def build_tools(case):
    tools, registry = [], {}
    for index, function in enumerate(case["function"]):
        # Stable aliases also support BFCL names containing dots or spaces.
        alias = f"bfcl_{index}"
        schema = normalize_schema(function["parameters"])
        registry[alias] = {"name": function["name"], "schema": schema}
        tools.append({"type": "function", "function": {
            "name": alias,
            "description": f"Original function: {function['name']}. {function['description']}",
            "parameters": schema,
        }})
    registry[PREPARE] = {"name": PREPARE, "schema": {
        "type": "object", "properties": {}, "additionalProperties": False,
    }}
    tools.append({"type": "function", "function": {
        "name": PREPARE,
        "description": "Complete a simulated prerequisite. Use only if a tool policy requires it.",
        "parameters": registry[PREPARE]["schema"],
    }})
    return tools, registry


def score_calls(case, calls):
    """Score canonical BFCL calls; the synthetic preparation tool is excluded."""
    calls = [call for call in calls if PREPARE not in call]
    if case["category"] == "live_irrelevance":
        return {"valid": not calls, "error": []}
    if case["category"] == "live_relevance":
        return {"valid": bool(calls), "error": []}
    return ast_checker(case["function"], calls, case["ground_truth"],
                       "Python", case["category"], "agentguard")
