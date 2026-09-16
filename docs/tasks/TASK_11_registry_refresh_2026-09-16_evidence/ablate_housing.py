"""Compare July full rebuilds using subtype versus production activity selection.

Keep only shipped D rows as the base, because the production merge is additive.
Neither this script nor the housing stage adopts these scratch registries.
"""
import json
import sys
import tempfile
from pathlib import Path
import pandas as pd
from scripts import build_reference_from_bbl as builder

out = Path(sys.argv[1])
reference = pd.read_csv(builder.REFERENCE_PATH, dtype=str, keep_default_na=False)
production = builder.active_business_lanes

def old_rule(frame):
    active = frame.LICENSESTATUS.eq('Active') & frame.LICENSETYPE.eq('Business License')
    lanes = pd.Series('ineligible', index=frame.index)
    lanes.loc[active] = 'storefront'
    lanes.loc[active & frame.LICENSESUBTYPE.isin(builder.EXCLUDED_SUBTYPES)] = 'housing'
    return lanes

with tempfile.TemporaryDirectory() as scratch:
    base = Path(scratch) / 'base.csv'
    reference[reference.entity_id.str.startswith('D')].to_csv(base, index=False)
    builder.REFERENCE_PATH = str(base)
    builder.active_business_lanes = old_rule
    old, _ = builder.build_reference('data/raw/DC_Basic_Business_Licenses.csv')
    builder.active_business_lanes = production
    new, _ = builder.build_reference('data/raw/DC_Basic_Business_Licenses.csv')
summary = dict(old_total=len(old), new_total=len(new),
               added_ids=sorted(set(new.entity_id)-set(old.entity_id)),
               removed_ids=sorted(set(old.entity_id)-set(new.entity_id)))
(out / 'housing_ablation.json').write_text(json.dumps(summary, indent=2)+'\n')
print(json.dumps(summary, indent=2))
