# Notes: tenant_cases_v2_housing_pool.csv

Five tenant-shaped rows aimed at large corporate owners and managers. **Not
part of Tier A.** The expected ids are BBL housing licences, which the shipped
registry excludes, so the rows are scored only against the registry plus the
housing lane, by `scripts/diagnose_housing_pool.py`.

| Row | What it tests |
|---|---|
| T101 | Greystar manages 2140 L St NW (rent registry, `property_manager`) but holds no BBL licence there. The matcher cannot reach a manager, so the row must stay REVIEW and must not resolve to a colocated licensee. |
| T102 | An owner LLC entered by its registered name resolves to its own licence. |
| T103 | The licence's address, `1400 FLORIDA AVE`, carries no quadrant, and Florida Ave runs through NE and NW. A quadrant-less registry address must not earn HIGH. The matcher returns HIGH today, so this row fails by design. |
| T104 | A generic tenant phrase at an apartment building must not resolve. |
| T105 | A national owner entered by name resolves to its licence. On the shipped registry the same entry resolves MEDIUM to the unrelated *Equity Housing*. |

Every id and address was copied from the 2026-09-16 BBL export through the
housing builder. No row names a natural person.
