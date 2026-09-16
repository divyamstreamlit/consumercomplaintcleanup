"""Read-only split audit. Writes aggregate evidence to the requested directory."""
import json
import sys
import warnings
from pathlib import Path
import pandas as pd
from scripts.bbl_activity import classify_activities, active_business_lanes

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
summary = {}
for tag, path in [('july', 'data/raw/DC_Basic_Business_Licenses.csv'),
                  ('september', 'data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv')]:
    df = pd.read_csv(path, dtype=str, keep_default_na=False, low_memory=False)
    active = df[(df.LICENSESTATUS == 'Active') & (df.LICENSETYPE == 'Business License')]
    with warnings.catch_warnings(record=True) as caught:
        lanes = active_business_lanes(active)
        vocabulary = pd.Series(sorted(df.BUSINESSACTIVITY.unique()))
        classes = classify_activities(vocabulary)
    pd.DataFrame({'activity': vocabulary, 'classification': classes}).to_csv(out / f'{tag}_vocabulary.csv', index=False)
    summary[tag] = {'active_business_rows': len(active), 'lanes': lanes.value_counts().to_dict(),
                    'unclassified_nonblank': [], 'warnings': [str(w.message) for w in caught]}
    if tag == 'july':
        truth = active.LICENSESUBTYPE.isin({'Housing: Residential', 'Housing: Transient'})
        calibration = pd.crosstab(active.BUSINESSACTIVITY, truth).rename(columns={False:'nonhousing', True:'housing'})
        calibration.to_csv(out / 'housing_calibration.csv')
        summary[tag].update(housing_admitted=int((truth & lanes.eq('storefront')).sum()),
                            nonhousing_excluded=int((~truth & lanes.eq('housing')).sum()),
                            subtype_housing=int(truth.sum()))
    else:
        category = active.CATEGORYSERVICETYPE.isin({'Housing and Lodging Services', 'Short Term/Vacation Rental'})
        disagreements = active[category != lanes.eq('housing')]
        disagreements.groupby(['BUSINESSACTIVITY', 'CATEGORYSERVICETYPE']).size().rename('rows').to_csv(out / 'category_disagreements.csv')
        summary[tag]['category_housing'] = int(category.sum())
(out / 'housing_summary.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps(summary, indent=2))
