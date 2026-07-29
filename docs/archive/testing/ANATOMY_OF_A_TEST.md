# Anatomy of a Test Row

*When to read: before you write your first row. Authoritative spec:
`data/synthetic/EVAL_CSV_SPEC.md`.*

## The six columns
```
complaint_id, entered_business_name, entered_address, expected_entity_id, expected_outcome, test_category
```

| Column | What goes in it |
|---|---|
| `complaint_id` | Any unique id for the row (e.g. `C201`). Just don't collide with existing ones in the same file. |
| `entered_business_name` | The **messy** name a complainant typed. This is what you're testing. |
| `entered_address` | The messy address (may be partial, colloquial, or blank). |
| `expected_entity_id` | The **real** registry id you expect it to resolve to — or **blank** (see rule below). |
| `expected_outcome` | One of `HIGH`, `MEDIUM`, `REVIEW`, `NO_MATCH`. |
| `test_category` | A short label for the pattern you're testing (e.g. `typo`, `franchise_tie`, `multi_tenant_building`). Free text; used to group the results table. |

## The four outcomes
- **HIGH** — confident match; exact name or address-confirmed (e.g. right street number).
- **MEDIUM** — matched to an entity, but not fully confirmed (e.g. right business, no street number given).
- **REVIEW** — ambiguous; a human should decide. Ties between franchise locations land here.
- **NO_MATCH** — nothing credible in the registry.

## ⚠️ The rule everyone gets wrong
> The grader only checks `expected_entity_id` on rows whose `expected_outcome`
> is **HIGH** or **MEDIUM**. For **REVIEW** and **NO_MATCH** rows, leave
> `expected_entity_id` **blank** — by definition there is no single correct
> entity, so asserting one is a mistake.

This is enforced in `scripts/eval_against_labels.py` (`_entity_match`): REVIEW/
NO_MATCH rows pass on entity as long as the *outcome* matches.

## ⚠️ The other gotcha
`EVAL_CSV_SPEC.md` shows old example ids like `E001`–`E035`. **Those were
retired.** Every new row must use a **currently-real** id copied from
`data/reference/dc_businesses.csv` — today those are `B#####` (Basic Business
License) and `D#####` (DSLBD) rows. **Never invent an id.** If you can't find a
real one, your row should probably be `NO_MATCH` with a blank id.
