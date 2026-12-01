import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11 fallback
    tomllib = None

ROOT = Path(__file__).resolve().parents[2]
EXERCISE = ROOT / "exercises/practice/matching-brackets"
WORK = Path(__file__).resolve().parent
CANONICAL = (
    Path.home()
    / ".cache/exercism/configlet/problem-specifications"
    / "exercises/matching-brackets/canonical-data.json"
)
SELECTED_UUIDS = (
    "81ec11da-38dd-442a-bcf9-3de7754609a5",
    "287f0167-ac60-4b64-8452-a0aa8f4e5238",
    "6c3615a3-df01-4130-a731-8ef5f5d78dac",
)
BEFORE_COUNTS = {"included": 20, "excluded": 0}


def run_command(command, cwd):
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True)


def get_versions():
    commands = {
        "Python": ["python3", "--version"],
        "Make": ["make", "--version"],
        "C compiler": ["cc", "--version"],
    }
    versions = {}
    for name, command in commands.items():
        result = run_command(command, ROOT)
        lines = (result.stdout or result.stderr).splitlines()
        versions[name] = lines[0] if lines else f"exit {result.returncode}"
    return versions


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
                raise ValueError(f"Invalid or duplicate TOML section at line {lineno}: {raw_line}")
            data[section] = {}
            current = data[section]
            continue
        if current is None or "=" not in line:
            raise ValueError(f"Invalid TOML line {lineno}: {raw_line}")
        key, raw_val = (part.strip() for part in line.split("=", 1))
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            raise ValueError(f"Invalid TOML key at line {lineno}: {key}")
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


def function_name(description):
    slug = re.sub(r"[^a-z0-9]+", "_", description.lower()).strip("_")
    return "test_" + slug


def verify_canonical(tests_data, errors):
    if not CANONICAL.exists():
        return "not present locally (skipped)"

    canonical_cases = json.loads(CANONICAL.read_text())["cases"]
    expected = {case["uuid"]: case for case in canonical_cases}

    missing = set(expected) - set(tests_data)
    extra = set(tests_data) - set(expected)
    if missing:
        errors.append(f"Missing canonical UUIDs: {sorted(missing)}")
    if extra:
        errors.append(f"Extra non-canonical UUIDs: {sorted(extra)}")

    for uuid in sorted(set(expected) & set(tests_data)):
        case = expected[uuid]
        entry = tests_data[uuid]
        if entry.get("description") != case["description"]:
            errors.append(f"Description mismatch for {uuid}")
        if case.get("reimplements") is not None:
            if entry.get("reimplements") != case["reimplements"]:
                errors.append(f"Reimplements mismatch for {uuid}")
        elif "reimplements" in entry:
            errors.append(f"Unexpected reimplements key for {uuid}")

    return f"verified ({len(canonical_cases)} canonical cases)"


def main():
    errors = []

    config = json.loads((EXERCISE / ".meta/config.json").read_text())
    files = config["files"]
    solution_c = next(f for f in files["solution"] if f.endswith(".c"))
    solution_h = next(f for f in files["solution"] if f.endswith(".h"))
    test_file = next(f for f in files["test"] if f.endswith(".c"))
    example_c = next(f for f in files["example"] if f.endswith(".c"))
    example_h = next(f for f in files["example"] if f.endswith(".h"))

    # Confirm the learner stub in the working tree remains unsolved.
    stub_source = (EXERCISE / solution_c).read_text()
    if "is_paired" in stub_source:
        errors.append(f"Learner stub {solution_c} appears to be solved.")

    tests_data = load_toml(EXERCISE / ".meta/tests.toml")
    if not tests_data:
        errors.append("No entries found in tests.toml.")

    canonical_status = verify_canonical(tests_data, errors)

    cases = []
    for uuid, entry in tests_data.items():
        if not isinstance(entry, dict) or "description" not in entry:
            errors.append(f"Malformed TOML entry for {uuid}.")
            continue
        cases.append(
            {
                "uuid": uuid,
                "description": entry["description"],
                "included": entry.get("include", True) is not False,
                "comment": entry.get("comment", ""),
            }
        )

    included = [c for c in cases if c["included"]]
    excluded = [c for c in cases if not c["included"]]

    if not included:
        errors.append("Zero included cases found.")

    for uuid in SELECTED_UUIDS:
        entry = tests_data.get(uuid)
        if not entry:
            errors.append(f"Selected UUID missing from tests.toml: {uuid}")
            continue
        test_fn = function_name(entry["description"])
        comment = entry.get("comment", "").strip()
        if not comment:
            errors.append(f"Missing comment rationale for selected UUID {uuid}.")
        elif test_fn not in comment:
            errors.append(
                f"Comment rationale for {uuid} does not name test {test_fn}."
            )

    source_test = (EXERCISE / test_file).read_text()
    pattern = re.compile(
        r"static\s+void\s+(test_\w+)\s*\(\s*void\s*\)\s*\{.*?\n\}",
        re.DOTALL,
    )
    functions = {m.group(1): m.group(0) for m in pattern.finditer(source_test)}
    run_tests = re.findall(r"RUN_TEST\s*\(\s*(test_\w+)\s*\)", source_test)

    if len(run_tests) != len(cases):
        errors.append(
            f"Mismatch: {len(cases)} TOML cases vs {len(run_tests)} RUN_TEST entries."
        )

    test_source = source_test
    evidence = []

    for case in cases:
        name = function_name(case["description"])
        if name not in functions or name not in run_tests:
            errors.append(
                f"Could not match UUID {case['uuid']} to test function {name}."
            )
            continue

        body = functions[name]
        if case["included"]:
            updated_body = re.sub(r"TEST_IGNORE\s*\(\s*\)\s*;", "", body)
            test_source = test_source.replace(body, updated_body, 1)
        elif "TEST_IGNORE();" not in body:
            errors.append(f"Excluded test {name} is not ignored.")

        expected = re.search(r"TEST_ASSERT_(TRUE|FALSE)\s*\(", body)
        input_match = re.search(
            r'const char\s*\*input\s*=\s*("(?:\\.|[^"\\])*")',
            body,
            re.DOTALL,
        )
        evidence.append(
            f"UUID: {case['uuid']}\n"
            f"Description: {case['description']}\n"
            f"Function: {name}\n"
            f"Input: {input_match.group(1) if input_match else 'See test source'}\n"
            f"Expected: {expected.group(1) if expected else 'Not found'}\n"
            f"Included: {case['included']}\n"
            f"---\n"
        )

    versions = get_versions()

    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp) / "matching-brackets"
        shutil.copytree(EXERCISE, scratch)

        # Substitute the reference implementation ONLY in the scratch copy.
        shutil.copy2(scratch / example_c, scratch / solution_c)
        shutil.copy2(scratch / example_h, scratch / solution_h)
        (scratch / test_file).write_text(test_source)

        clean = run_command(["make", "clean"], scratch)
        test = run_command(["make", "test"], scratch)

    output = test.stdout + "\n" + test.stderr
    clean_output = clean.stdout + "\n" + clean.stderr
    clean_ansi = re.sub(r"\x1b\[[0-9;]*m", "", output)

    summary = re.search(
        r"(\d+)\s+Tests?\s+(\d+)\s+Failures?\s+(\d+)\s+Ignored?",
        clean_ansi,
        re.IGNORECASE,
    )

    if clean.returncode != 0:
        errors.append(f"make clean failed with exit code {clean.returncode}.")
    if test.returncode != 0:
        errors.append(f"make test failed with exit code {test.returncode}.")

    executed_total = 0
    if summary is None:
        errors.append("Unity test summary was not found.")
    else:
        executed_total, actual_failures, actual_ignored = map(int, summary.groups())
        if executed_total == 0:
            errors.append("Zero-test run detected.")
        if executed_total != len(cases):
            errors.append(f"Expected {len(cases)} tests; got {executed_total}.")
        if actual_failures != 0:
            errors.append(f"Unity reported {actual_failures} failures.")
        if actual_ignored != len(excluded):
            errors.append(
                f"Expected {len(excluded)} ignored tests; got {actual_ignored}."
            )

    (WORK / "test-inputs.txt").write_text("\n".join(evidence))
    (WORK / "tool-versions.txt").write_text(
        "\n".join(f"{name}: {version}" for name, version in versions.items()) + "\n"
    )

    result_text = (
        f"Total canonical cases: {len(cases)}\n"
        f"Included before: {BEFORE_COUNTS['included']}, Excluded before: {BEFORE_COUNTS['excluded']}\n"
        f"Included after: {len(included)}, Excluded after: {len(excluded)}\n"
        f"Executed cases: {executed_total}\n"
        f"Canonical metadata check: {canonical_status}\n"
        f"Learner stub unsolved: {'yes' if 'is_paired' not in stub_source else 'no'}\n"
        f"make clean exit code: {clean.returncode}\n"
        f"make test exit code: {test.returncode}\n"
        f"\nMAKE CLEAN OUTPUT:\n{clean_output}\n"
        f"\nTEST OUTPUT:\n{output}\n"
        f"\nERRORS:\n" + ("\n".join(errors) if errors else "None") + "\n"
    )
    (WORK / "checker-results.txt").write_text(result_text)
    print(result_text)

    if errors:
        raise SystemExit(1)

    print("REFERENCE VALIDATION PASSED")


if __name__ == "__main__":
    main()
