#!/usr/bin/env python3
"""Task R48-T032 verification script with evidence capture."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(__file__).resolve().parent
REUSABLE_CHECK = ROOT / "tools/course_checks/r48-t032.py"


def load_reusable():
    spec = importlib.util.spec_from_file_location("r48_t032", REUSABLE_CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def get_versions(run_command):
    commands = {
        "Python (system)": ["python3", "--version"],
        "Python (venv)": [str(ROOT / ".venv/bin/python"), "--version"],
        "Make": ["make", "--version"],
        "C compiler": ["cc", "--version"],
    }
    versions = {}
    for label, cmd in commands.items():
        res = run_command(cmd, ROOT)
        lines = (res.stdout or res.stderr).splitlines()
        versions[label] = lines[0] if lines else f"exit {res.returncode}"
    return versions


def main():
    checker = load_reusable()
    res = checker.run_checks()
    versions = get_versions(checker.run_command)

    (WORK / "test-inputs.txt").write_text("\n".join(res["evidence"]) + "\n")
    (WORK / "tool-versions.txt").write_text(
        "\n".join(f"{k}: {v}" for k, v in versions.items()) + "\n"
    )

    report = (
        f"Canonical cases: {res['canonical_count']}\n"
        f"Local TOML entries: {res['toml_count']}\n"
        f"Excluded entries: {res['excluded_count']}\n"
        f"Expected generated tests: {res['included_count']}\n"
        f"Executed cases: {res['executed_count']}\n"
        f"Missing UUIDs: {res['missing']}\n"
        f"Extra UUIDs: {res['extra']}\n"
        f"Two-copy generation exact match: {res['two_gen_exact_match']}\n"
        f"Two-copy generation normalized match: {res['two_gen_norm_match']}\n"
        f"Learner stub unsolved: {'yes' if res['stub_unsolved'] else 'no'}\n"
        f"make clean exit code: {res['clean_rc']}\n"
        f"make test exit code: {res['test_rc']}\n\n"
        f"MAKE CLEAN OUTPUT:\n{res['clean_output']}\n"
        f"TEST OUTPUT:\n{res['test_output']}\n"
        f"ERRORS:\n" + ("\n".join(res["errors"]) if res["errors"] else "None") + "\n"
    )
    (WORK / "checker-results.txt").write_text(report)
    print(report)

    if res["errors"]:
        raise SystemExit(1)

    print("BOB REFERENCE VALIDATION PASSED")


if __name__ == "__main__":
    main()
