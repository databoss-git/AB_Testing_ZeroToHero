"""Validate generated artifacts, provenance, and immutable baseline data."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path):
    def reject_constant(value):
        raise ValueError(f"Non-standard JSON numeric constant: {value}")
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)


def parse_percent_source(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines and lines[0].strip() == "# ---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "# ---"), None)
        if end is None:
            raise ValueError("Unterminated Jupytext metadata header")
        lines = lines[end + 1:]
    cells = []
    kind, buffer = None, []

    def flush():
        nonlocal kind, buffer
        if kind is None:
            return
        source = "\n".join(buffer).strip("\n")
        if kind == "markdown":
            source = "\n".join(
                line[2:] if line.startswith("# ") else line[1:] if line == "#" else line
                for line in source.split("\n")
            )
        cells.append((kind, source))
        kind, buffer = None, []

    for line in lines:
        match = re.match(r"^# %%\s*(?:\[(markdown)\])?\s*$", line)
        if match:
            flush()
            kind = "markdown" if match.group(1) else "code"
        elif kind is not None:
            buffer.append(line)
        elif line.strip():
            raise ValueError(f"Unexpected text outside Jupytext cells: {line!r}")
    flush()
    return cells


def main() -> None:
    outputs = ROOT / "outputs"
    required = [
        outputs / "facts.json",
        outputs / "charts.json",
        outputs / "experiment_design_specification.json",
        outputs / "run_manifest.json",
        ROOT / "memo.md",
        ROOT / "notebooks" / "checkout_ab_test.ipynb",
    ]
    missing = [str(path.relative_to(ROOT)) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing generated artifacts: {missing}")

    facts = read_json(outputs / "facts.json")
    charts = read_json(outputs / "charts.json")
    manifest = read_json(outputs / "run_manifest.json")
    if not isinstance(facts, dict) or not facts:
        raise ValueError("facts.json must be a non-empty JSON object")
    if not isinstance(charts, dict):
        raise ValueError("charts.json must be a JSON object")
    if manifest.get("fact_count") != len(facts):
        raise ValueError("run_manifest fact_count does not match facts.json")
    if manifest.get("chart_count") != len(charts):
        raise ValueError("run_manifest chart_count does not match charts.json")

    source_path = ROOT / manifest["analysis_source"]
    if sha256(source_path) != manifest["analysis_source_sha256"]:
        raise ValueError("Analysis source hash differs from run_manifest")
    for relative, expected_hash in manifest.get("analysis_modules", {}).items():
        path = ROOT / relative
        if not path.is_file() or sha256(path) != expected_hash:
            raise ValueError(f"Analysis module missing or changed since analysis: {relative}")
    for relative, expected_hash in manifest["input_files"].items():
        path = ROOT / relative
        if not path.is_file() or sha256(path) != expected_hash:
            raise ValueError(f"Input file missing or changed since analysis: {relative}")

    baseline_hashes = ROOT / "audit" / "baseline" / "data.sha256"
    if baseline_hashes.is_file():
        for line in baseline_hashes.read_text(encoding="utf-8").splitlines():
            expected_hash, relative = line.split(maxsplit=1)
            relative = relative.lstrip("*")
            path = ROOT / relative
            if not path.is_file() or sha256(path) != expected_hash:
                raise ValueError(f"Baseline dataset hash mismatch: {relative}")

    notebook = read_json(ROOT / "notebooks" / "checkout_ab_test.ipynb")
    metadata = notebook.get("metadata", {}).get("jupytext", {})
    if metadata.get("formats") != "ipynb,py:percent":
        raise ValueError("Notebook is missing paired Jupytext format metadata")
    notebook_cells = notebook.get("cells", [])
    notebook_source = "\n".join(
        "".join(cell.get("source", [])) for cell in notebook_cells
    )
    notebook_pairs = [
        ("markdown" if cell.get("cell_type") == "markdown" else "code",
         "".join(cell.get("source", [])).strip("\n"))
        for cell in notebook_cells
    ]
    source_pairs = parse_percent_source(ROOT / "notebooks" / "checkout_ab_test.py")
    if notebook_pairs != source_pairs:
        raise ValueError("Notebook cell sources are out of sync with canonical checkout_ab_test.py")
    for marker in ("sensitivity_data", "itt_all", "payment_failure_itt"):
        if marker not in notebook_source:
            raise ValueError(f"Notebook does not contain expected current source marker: {marker}")
    for marker in ("clean = exp[", "strat_diff", "bot_rule_hist_flag_rate"):
        if marker in notebook_source:
            raise ValueError(f"Notebook contains stale analysis marker: {marker}")
    code_cells = [cell for cell in notebook.get("cells", []) if cell.get("cell_type") == "code"]
    unexecuted = [index for index, cell in enumerate(code_cells) if cell.get("execution_count") is None]
    errors = [
        (index, output.get("ename"), output.get("evalue"))
        for index, cell in enumerate(code_cells)
        for output in cell.get("outputs", [])
        if output.get("output_type") == "error"
    ]
    if unexecuted or errors:
        raise ValueError(f"Notebook execution is incomplete or failed: unexecuted={unexecuted}, errors={errors}")

    memo = (ROOT / "memo.md").read_text(encoding="utf-8")
    if "Do not ship the one-page checkout" not in memo:
        raise ValueError("Memo is missing its decision recommendation")
    if "not evidence of a timestamped, pre-launch preregistration" not in memo:
        raise ValueError("Memo is missing the retrospective design-specification caveat")


    # PNG chart integrity
    chart_files = manifest.get("chart_files", {})
    if len(chart_files) != 6:
        raise ValueError(
            f"Expected 6 chart files in run_manifest; found {len(chart_files)}"
        )
    chart_dir = outputs / "charts"
    for filename, expected_hash in chart_files.items():
        if Path(filename).name != filename:
            raise ValueError(f"Invalid chart filename in manifest: {filename}")
        path = chart_dir / filename
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"Chart file missing or empty: {path}")
        if path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError(f"Invalid PNG signature: {path}")
        if sha256(path) != expected_hash:
            raise ValueError(f"Chart hash mismatch: {filename}")

    print("PASS: generated artifacts, notebook pairing, provenance, and baseline data hashes")
    print(f"facts={len(facts)} charts={len(charts)} inputs={len(manifest['input_files'])}")


if __name__ == "__main__":
    main()
