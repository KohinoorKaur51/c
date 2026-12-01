#!/usr/bin/env python3
"""Reusable focused regeneration and reference-test check for bob (R48-T032)."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11 fallback
    tomllib = None

ROOT = Path(__file__).resolve().parents[2]
EXERCISE = ROOT / "exercises/practice/bob"
CANONICAL = (
    Path.home()
    / ".cache/exercism/configlet/problem-specifications"
    / "exercises/bob/canonical-data.json"
)


def parse_toml_fallback(text):
    """Strict minimal TOML parser for [uuid] tables on Python < 3.11."""
    data = {}
    current = None
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            if not section or section in data:
                raise ValueError(f"Invalid TOML section at line {lineno}: {raw_line}")
            data[section] = {}
            current = data[section]
            continue
        if current is None or "=" not in line:
            raise ValueError(f"Invalid TOML line {lineno}: {raw_line}")
        key, raw_val = (part.strip() for part in line.split("=", 1))
        if raw_val == "true":
            val = True
        elif raw_val == "false":
            val = False
        elif raw_val.startswith('"') and raw_val.endswith('"'):
            val = json.loads(raw_val)
        else:
            raise ValueError(f"Unsupported TOML value at line {lineno}: {raw_val}")
        current[key] = val
    return data


def load_toml(path):
    text = path.read_text()
    if tomllib is not None:
        return tomllib.loads(text)
    return parse_toml_fallback(text)


def generator_python():
    venv_python = ROOT / ".venv/bin/python"
    return str(venv_python if venv_python.exists() else sys.executable)


def run_command(command, cwd):
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True)


def function_name(description):
    slug = re.sub(r"[^a-z0-9]+", "_", description.lower()).strip("_")
    return "test_" + slug


def normalize_generated_c(text):
    """Normalize formatting whitespace and any generated timestamp comments."""
    lines = [
        line for line in text.splitlines()
        if not re.match(r"^\s*//\s*Generated\b", line)
    ]
    collapsed = re.sub(r"\s+", " ", "\n".join(lines)).strip()
    collapsed = re.sub(r"\(\s+", "(", collapsed)
    return re.sub(r"\s+\)", ")", collapsed)


def regenerate_in_temp_copy():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "repo"
        shutil.copytree(EXERCISE, tmp / "exercises/practice/bob")
        shutil.copytree(ROOT / "bin", tmp / "bin")
        res = run_command([generator_python(), "bin/generate_tests", "bob"], tmp)
        if res.returncode != 0:
            raise RuntimeError(
                f"bin/generate_tests failed (exit {res.returncode}):\n{res.stdout}\n{res.stderr}"
            )
        return (tmp / "exercises/practice/bob/test_bob.c").read_text()


def run_checks():
    if not CANONICAL.exists():
        raise RuntimeError(f"Canonical data not found: {CANONICAL}")

    config = json.loads((EXERCISE / ".meta/config.json").read_text())
    canonical_cases = json.loads(CANONICAL.read_text())["cases"]
    tests = load_toml(EXERCISE / ".meta/tests.toml")

    errors = []
    expected = {case["uuid"]: case for case in canonical_cases}

    missing = set(expected) - set(tests)
    extra = set(tests) - set(expected)
    if missing:
        errors.append(f"Missing canonical UUIDs: {sorted(missing)}")
    if extra:
        errors.append(f"Extra UUIDs in tests.toml: {sorted(extra)}")

    for uuid in sorted(set(expected) & set(tests)):
        case = expected[uuid]
        entry = tests[uuid]
        if entry.get("description") != case["description"]:
            errors.append(f"Description mismatch: {uuid}")
        if case.get("reimplements") is not None:
            if entry.get("reimplements") != case["reimplements"]:
                errors.append(f"Reimplements mismatch: {uuid}")
        elif "reimplements" in entry:
            errors.append(f"Unexpected reimplements key: {uuid}")
        if entry.get("include") is True:
            errors.append(f"Unexpected explicit include = true: {uuid}")

    reimplemented = {
        entry["reimplements"]
        for entry in tests.values()
        if entry.get("include", True) and "reimplements" in entry
    }
    included = [
        case for case in canonical_cases
        if case["uuid"] in tests
        and tests[case["uuid"]].get("include", True) is not False
        and case["uuid"] not in reimplemented
    ]
    excluded = [
        uuid for uuid, entry in tests.items()
        if entry.get("include") is False
    ]

    if not included:
        errors.append("Zero included cases found.")

    files = config["files"]
    solution_c = next(f for f in files["solution"] if f.endswith(".c"))
    solution_h = next(f for f in files["solution"] if f.endswith(".h"))
    test_file = next(f for f in files["test"] if f.endswith(".c"))
    example_c = next(f for f in files["example"] if f.endswith(".c"))
    example_h = next(f for f in files["example"] if f.endswith(".h"))

    stub_source = (EXERCISE / solution_c).read_text()
    if "hey_bob" in stub_source:
        errors.append(f"Learner stub {solution_c} appears to be solved.")

    # Regenerate in two fresh temporary copies and compare.
    gen_one = regenerate_in_temp_copy()
    gen_two = regenerate_in_temp_copy()
    two_gen_exact_match = gen_one == gen_two
    two_gen_norm_match = normalize_generated_c(gen_one) == normalize_generated_c(gen_two)
    if not two_gen_exact_match:
        errors.append("Two fresh temporary test generations did not match identically.")

    repo_test_source = (EXERCISE / test_file).read_text()
    if normalize_generated_c(gen_one) != normalize_generated_c(repo_test_source):
        errors.append(
            f"Checked-in {test_file} differs semantically from bin/generate_tests output."
        )

    pattern = re.compile(
        r"static\s+void\s+(test_\w+)\s*\(\s*void\s*\)\s*\{.*?\n\}",
        re.DOTALL,
    )
    functions = {m.group(1): m.group(0) for m in pattern.finditer(repo_test_source)}
    run_tests = re.findall(r"RUN_TEST\s*\(\s*(test_\w+)\s*\)", repo_test_source)
    if len(run_tests) != len(included):
        errors.append(
            f"Expected {len(included)} RUN_TEST entries; found {len(run_tests)}."
        )

    enabled_source = repo_test_source
    evidence = []
    for case in included:
        name = function_name(case["description"])
        body = functions.get(name)
        if body is None or name not in run_tests:
            errors.append(f"Missing generated test function: {name}")
            continue
        if "TEST_ASSERT_EQUAL_STRING" not in body:
            errors.append(f"Expected TEST_ASSERT_EQUAL_STRING in {name}")
        enabled_body = re.sub(r"TEST_IGNORE\s*\(\s*\)\s*;", "", body)
        enabled_source = enabled_source.replace(body, enabled_body, 1)
        evidence.append(
            f"UUID: {case['uuid']}\n"
            f"Description: {case['description']}\n"
            f"Function: {name}\n"
            f"Input: {case.get('input', {}).get('heyBob')!r}\n"
            f"Expected: {case.get('expected')!r}\n"
            f"Included: yes\n---"
        )

    with tempfile.TemporaryDirectory() as td:
        scratch = Path(td) / "bob"
        shutil.copytree(EXERCISE, scratch)
        shutil.copy2(scratch / example_c, scratch / solution_c)
        shutil.copy2(scratch / example_h, scratch / solution_h)
        (scratch / test_file).write_text(enabled_source)

        clean = run_command(["make", "clean"], scratch)
        test = run_command(["make", "test"], scratch)

    output = test.stdout + "\n" + test.stderr
    clean_output = clean.stdout + "\n" + clean.stderr
    plain_output = re.sub(r"\x1b\[[0-9;]*m", "", output)

    summary = re.search(
        r"(\d+)\s+Tests?\s+(\d+)\s+Failures?\s+(\d+)\s+Ignored?",
        plain_output,
        re.IGNORECASE,
    )
    if clean.returncode != 0:
        errors.append(f"make clean failed with exit code {clean.returncode}.")
    if test.returncode != 0:
        errors.append(f"make test failed with exit code {test.returncode}.")

    executed_total = 0
    if summary is None:
        errors.append("Unity test summary not found.")
    else:
        executed_total, failures, ignored = map(int, summary.groups())
        if executed_total == 0:
            errors.append("Zero-test run detected.")
        if executed_total != len(included):
            errors.append(
                f"Expected {len(included)} executed tests; got {executed_total}."
            )
        if failures != 0:
            errors.append(f"Unity reported {failures} failures.")
        if ignored != 0:
            errors.append(f"Unity reported {ignored} ignored tests.")

    return {
        "canonical_count": len(canonical_cases),
        "toml_count": len(tests),
        "excluded_count": len(excluded),
        "included_count": len(included),
        "executed_count": executed_total,
        "missing": sorted(missing),
        "extra": sorted(extra),
        "two_gen_exact_match": two_gen_exact_match,
        "two_gen_norm_match": two_gen_norm_match,
        "stub_unsolved": "hey_bob" not in stub_source,
        "clean_rc": clean.returncode,
        "test_rc": test.returncode,
        "clean_output": clean_output,
        "test_output": output,
        "evidence": evidence,
        "errors": errors,
    }


def main():
    res = run_checks()
    print(f"Canonical cases: {res['canonical_count']}")
    print(f"Local TOML entries: {res['toml_count']}")
    print(f"Excluded entries: {res['excluded_count']}")
    print(f"Expected generated tests: {res['included_count']}")
    print(f"Executed cases: {res['executed_count']}")
    print(f"Two-copy generation identical: {res['two_gen_exact_match']}")
    print(f"Learner stub unsolved: {'yes' if res['stub_unsolved'] else 'no'}")
    print(f"ERRORS: {', '.join(res['errors']) if res['errors'] else 'None'}")
    if res["errors"]:
        raise SystemExit(1)
    print("BOB REPRODUCIBILITY CHECK PASSED")


if __name__ == "__main__":
    main()
