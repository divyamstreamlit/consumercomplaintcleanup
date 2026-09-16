import json
import pandas as pd
from scripts.bbl_activity import active_business_lanes
from scripts.build_residential_reference import _text, _full_name, build_residential_reference
reports={}
for tag,path in [('july','data/raw/DC_Basic_Business_Licenses.csv'),('september','data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv')]:
 d=pd.read_csv(path,dtype=str,keep_default_na=False); h=d[active_business_lanes(d).eq('housing')]
 present=lambda col:h[col].map(_text).ne('') if col in h else pd.Series(False,index=h.index)
 r={'raw_rows':len(d),'housing_rows':len(h),'columns':list(d.columns),'populated':{c:int(present(c).sum()) for c in ['BILLINGENTITY','BUSINESSOWNERADDRESS','BILLINGADDRESS','ENTITYNAME']},'missing_columns':[c for c in ['BILLINGENTITY','BUSINESSOWNERADDRESS'] if c not in h]}
 r['billing_name_fallback_rows']=int((~present('ENTITYNAME') & present('BILLINGENTITY')).sum())
 r['owner_address_fallback_rows']=int((~present('BILLINGADDRESS') & present('BUSINESSOWNERADDRESS')).sum())
 owner=h.apply(lambda row:bool(_full_name(row,'BUSINESSOWNER')),axis=1)
 r['no_remaining_published_name_rows']=int((~present('ENTITYNAME') & ~owner & ~present('ENTITYTRADENAME')).sum())
 _,r['production_build_stats']=build_residential_reference(path)
 reports[tag]=r
print(json.dumps(reports,indent=2))
