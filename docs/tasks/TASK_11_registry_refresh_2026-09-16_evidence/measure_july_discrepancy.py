import pandas as pd,json
from pathlib import Path
from scripts import build_reference_from_bbl as b
out=Path('/tmp/task11-adoption')
original=b.active_business_lanes
def legacy(d):
 r=pd.Series('ineligible',index=d.index)
 active=d.LICENSESTATUS.eq('Active')&d.LICENSETYPE.eq('Business License')
 r.loc[active]='storefront';r.loc[active & d.LICENSESUBTYPE.isin(b.EXCLUDED_SUBTYPES)]='housing'
 return r
b.active_business_lanes=legacy
j,stats=b.build_reference('data/raw/DC_Basic_Business_Licenses.csv',replace_bbl=True)
b.active_business_lanes=original
r=pd.read_csv('data/reference/dc_businesses.csv',dtype=str,keep_default_na=False)
missing=r[~r.entity_id.isin(j.entity_id)];extra=j[~j.entity_id.isin(r.entity_id)]
print(stats);print('shipped only',missing.to_string(index=False));print('rebuilt only',extra.to_string(index=False))
missing.to_csv(out/'july_rebuild_shipped_only.csv',index=False);extra.to_csv(out/'july_rebuild_extra.csv',index=False)
d=pd.read_csv('data/raw/DC_Basic_Business_Licenses.csv',dtype=str,keep_default_na=False)
for _,x in missing.iterrows():
 hits=d[d.ENTITYTRADENAME.map(b.normalize_name).eq(b.normalize_name(x.registered_name))|d.ENTITYNAME.map(b.normalize_name).eq(b.normalize_name(x.registered_name))]
 print(x.entity_id,hits[['ENTITYTRADENAME','ENTITYNAME','PREMISEADDRESS','LICENSESTATUS','LICENSETYPE','BUSINESSACTIVITY']].to_string(index=False))
