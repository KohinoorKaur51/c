#!/usr/bin/env python3
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXERCISE = ROOT / "exercises/practice/bob"
CANONICAL = pathlib.Path.home() / (
    ".cache/exercism/configlet/problem-specifications/"
    "exercises/bob/canonical-data.json"
)


def run(command, cwd):
    result = subprocess.run(
        command, cwd=cwd, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    if result.returncode:
        raise RuntimeError(result.stdout)
    return result.stdout


def main():
    config = json.loads((EXERCISE / ".meta/config.json").read_text())
    canonical = json.loads(CANONICAL.read_text())
    metadata = tomllib.loads(
        (EXERCISE / ".meta/tests.toml").read_text()
    )

    cases = canonical["cases"]
    entries = [{"uuid": uuid, **values} for uuid, values in metadata.items()]

    expected = {case["uuid"]: case for case in cases}
    actual = {entry["uuid"]: entry for entry in entries}

    assert len(actual) == len(entries), "Duplicate UUID in tests.toml"
    assert set(actual) == set(expected), "Canonical UUID mismatch"

    for uuid, case in expected.items():
        assert actual[uuid]["description"] == case["description"], (
            f"Description mismatch: {uuid}"
        )
        assert actual[uuid].get("reimplements") == case.get("reimplements"), (
            f"Reimplementation mismatch: {uuid}"
        )
        assert actual[uuid].get("include") is not True, (
            f"Unexpected include=true: {uuid}"
        )

    excluded = [
        entry["uuid"] for entry in entries
        if entry.get("include") is False
    ]
    included_count = len(entries) - len(excluded)

    generated = (EXERCISE / config["files"]["test"][0]).read_text()
    run_tests = re.findall(r"RUN_TEST\(", generated)
    assert len(run_tests) == included_count, (
        f"Expected {included_count} generated tests, found {len(run_tests)}"
    )

    with tempfile.TemporaryDirectory() as temporary:
        scratch = pathlib.Path(temporary) / "bob"
        shutil.copytree(EXERCISE, scratch)

        for source, destination in zip(
            config["files"]["example"], config["files"]["solution"]
        ):
            shutil.copy2(scratch / source, scratch / destination)

        test_file = scratch / config["files"]["test"][0]
        content = test_file.read_text()
        content = "\n".join(line for line in content.splitlines() if "TEST_IGNORE();" not in line) + "\n"
        test_file.write_text(content)

        run(["make", "clean"], scratch)
        output = run(["make", "test"], scratch)

        match = re.search(
            r"(\d+) Tests\s+(\d+) Failures\s+(\d+) Ignored", output
        )
        assert match, "Could not read test summary:\n" + output

        total, failures, ignored = map(int, match.groups())
        assert total == included_count, (
            f"Expected {included_count} tests, ran {total}"
        )
        assert failures == 0, f"{failures} test failures"
        assert ignored == 0, f"{ignored} tests ignored"

    print("PASS: All canonical UUIDs and descriptions match.")
    print(f"PASS: {len(entries)} metadata entries; {len(excluded)} excluded.")
    print(f"PASS: {included_count} generated tests.")
    print(f"PASS: Reference tests: {total} run, 0 failures, 0 ignored.")


if __name__ == "__main__":
    main()
