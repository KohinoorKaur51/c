# Matching Brackets – Test Maintenance

## Exercise

`exercises/practice/matching-brackets`

## Canonical Case Count Summary

- Total canonical cases: 20
- Included before review: 20
- Excluded before review: 0
- Included after review: 20
- Excluded after review: 0
- Inclusion changes: 0 (no `include = false` entries added or removed)
- Learner stub status: `matching_brackets.c` remains unsolved (`#include "matching_brackets.h"` only).

## Selected UUID Mapping & Rationales

| UUID | Description | C Test Function | Input | Expected | Inclusion (Before -> After) | C Reference Operation & Rationale |
|---|---|---|---|---|---|---|
| `81ec11da-38dd-442a-bcf9-3de7754609a5` | `paired square brackets` | `test_paired_square_brackets` | `"[]"` | `true` | Included -> Included | `is_paired("[]")` calls `match(input)`: `is_opening('[')` recurses to `match(str + 1)` which stops on `is_closing(']')`, `is_matching('[', ']')` succeeds, and `match(closer + 1)` stops at `*str == '\0'`, returning `*res == '\0'` (`true`). |
| `287f0167-ac60-4b64-8452-a0aa8f4e5238` | `empty string` | `test_empty_string` | `""` | `true` | Included -> Included | `is_paired("")` calls `match("")`, which immediately hits `*str == '\0'` and returns `str`, so `*res == '\0'` evaluates to `true`. |
| `6c3615a3-df01-4130-a731-8ef5f5d78dac` | `unpaired brackets` | `test_unpaired_brackets` | `"[["` | `false` | Included -> Included | `is_paired("[[")` enters `is_opening('[')` for both `'['` characters; the inner `match` reaches `'\0'`, `is_matching('[', '\0')` returns `false`, and `match` returns `str` (`'['`) rather than `'\0'`, so `*res == '\0'` returns `false`. |

## Automated Validation

Run the temporary-directory reference check without altering working-tree exercise source files:

```bash
python3 work/R48-T031/check.py
```

Evidence outputs are recorded under `work/R48-T031/`:
- `work/R48-T031/checker-results.txt`
- `work/R48-T031/test-inputs.txt`
- `work/R48-T031/tool-versions.txt`
