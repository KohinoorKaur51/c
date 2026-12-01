
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXERCISE = ROOT / "exercises/practice/matching-brackets"
WORK = Path(__file__).resolve().parent


def run_command(command, cwd):
    result = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True
    )
    return result


def get_versions():
    commands = {
        "Python": ["python3", "--version"],
        "Make": ["make", "--version"],
        "C compiler": ["cc", "--version"]
    }

    versions = {}
    for name, command in commands.items():
        result = run_command(command, ROOT)
        versions[name] = (
            result.stdout or result.stderr
        ).splitlines()[0]

    return versions


def read_cases(tests_file):
    cases = []
    current = None

    for line in tests_file.read_text().splitlines():
        line = line.strip()

        if line.startswith("[") and line.endswith("]"):
            if current:
                cases.append(current)

            current = {
                "uuid": line[1:-1],
                "description": "",
                "included": True
            }

        elif current:
            description = re.match(
                r'description\s*=\s*"([^"]*)"', line
            )
            if description:
                current["description"] = description.group(1)

            if re.match(r"include\s*=\s*false", line):
                current["included"] = False

    if current:
        cases.append(current)

    return cases


def function_name(description):
    slug = re.sub(
        r"[^a-z0-9]+", "_", description.lower()
    ).strip("_")
    return "test_" + slug


def main():
    config_file = EXERCISE / ".meta/config.json"
    config = json.loads(config_file.read_text())

    solution_files = config["files"]["solution"]
    test_files = config["files"]["test"]
    example_files = config["files"]["example"]

    solution_c = next(
        name for name in solution_files if name.endswith(".c")
    )
    solution_h = next(
        name for name in solution_files if name.endswith(".h")
    )
    test_file = next(
        name for name in test_files if name.endswith(".c")
    )
    example_c = next(
        name for name in example_files if name.endswith(".c")
    )
    example_h = next(
        name for name in example_files if name.endswith(".h")
    )

    cases = read_cases(EXERCISE / ".meta/tests.toml")

    if not cases:
        raise RuntimeError("No canonical test cases found.")

    included = [case for case in cases if case["included"]]
    excluded = [case for case in cases if not case["included"]]

    source_test = (EXERCISE / test_file).read_text()

    functions = {}

    pattern = re.compile(
        r"static\s+void\s+(test_\w+)\s*"
        r"\(\s*void\s*\)\s*\{.*?\n\}",
        re.DOTALL
    )

    for match in pattern.finditer(source_test):
        functions[match.group(1)] = match.group(0)

    run_tests = re.findall(
        r"RUN_TEST\s*\(\s*(test_\w+)\s*\)",
        source_test
    )

    if len(run_tests) != len(cases):
        raise RuntimeError(
            f"Mismatch: {len(cases)} TOML cases, "
            f"{len(run_tests)} RUN_TEST entries."
        )

    test_source = source_test

    for case in cases:
        name = function_name(case["description"])

        if name not in functions or name not in run_tests:
            raise RuntimeError(
                f"Could not match UUID {case['uuid']} "
                f"to test function {name}."
            )

        body = functions[name]

        if case["included"]:
            body = re.sub(
                r"TEST_IGNORE\s*\(\s*\)\s*;",
                "",
                body
            )
        elif "TEST_IGNORE();" not in body:
            raise RuntimeError(
                f"Excluded test {name} is not ignored."
            )

        test_source = test_source.replace(
            functions[name], body, 1
        )

    evidence = []
    for case in cases:
        name = function_name(case["description"])
        body = functions[name]

        expected = re.search(
            r"TEST_ASSERT_(TRUE|FALSE)\s*\(",
            body
        )

        input_match = re.search(
            r'const char\s*\*input\s*=\s*("(?:\\.|[^"\\])*")',
            body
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

        # Substitute the reference implementation ONLY in scratch.
        shutil.copy2(
            scratch / example_c,
            scratch / solution_c
        )
        shutil.copy2(
            scratch / example_h,
            scratch / solution_h
        )

        (scratch / test_file).write_text(test_source)

        clean = run_command(["make", "clean"], scratch)
        test = run_command(["make", "test"], scratch)

        output = test.stdout + "\n" + test.stderr

        clean_output = clean.stdout + "\n" + clean.stderr

    clean_ansi = re.sub(r"\x1b\[[0-9;]*m", "", output)

    summary = re.search(
        r"(\d+)\s+Tests?\s+(\d+)\s+Failures?\s+(\d+)\s+Ignored?",
        clean_ansi,
        re.IGNORECASE
    )

    errors = []

    if clean.returncode != 0:
        errors.append("make clean failed.")

    if test.returncode != 0:
        errors.append("make test returned a nonzero exit code.")

    if summary is None:
        errors.append("Unity test summary was not found.")
    else:
        actual_total = int(summary.group(1))
        actual_failures = int(summary.group(2))
        actual_ignored = int(summary.group(3))

        if actual_total != len(cases):
            errors.append(
                f"Expected {len(cases)} tests; got {actual_total}."
            )

        if actual_failures != 0:
            errors.append(
                f"Unity reported {actual_failures} failures."
            )

        if actual_ignored != len(excluded):
            errors.append(
                f"Expected {len(excluded)} ignored tests; "
                f"got {actual_ignored}."
            )

    (WORK / "test-inputs.txt").write_text(
        "\n".join(evidence)
    )

    (WORK / "tool-versions.txt").write_text(
        "\n".join(
            f"{name}: {version}"
            for name, version in versions.items()
        ) + "\n"
    )

    result_text = (
        f"Total canonical cases: {len(cases)}\n"
        f"Expected included: {len(included)}\n"
        f"Expected excluded: {len(excluded)}\n"
        f"make clean exit code: {clean.returncode}\n"
        f"make test exit code: {test.returncode}\n"
        f"\nMAKE CLEAN OUTPUT:\n{clean_output}\n"
        f"\nTEST OUTPUT:\n{output}\n"
        f"\nERRORS:\n" + (
            "\n".join(errors) if errors else "None"
        ) + "\n"
    )

    (WORK / "checker-results.txt").write_text(result_text)

    print(result_text)

    if errors:
        raise SystemExit(1)

    print("REFERENCE VALIDATION PASSED")


if __name__ == "__main__":
    main()
