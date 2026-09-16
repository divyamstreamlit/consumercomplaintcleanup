from pathlib import Path
import pandas as pd, json, subprocess
from scripts import build_reference_from_bbl as b
from src.entity_ids import assign_entity_ids
out=Path('/tmp/task11-adoption');out.mkdir(exist_ok=True)
old=pd.read_csv('data/raw/DC_Basic_Business_Licenses.csv',dtype=str,keep_default_na=False)
new=pd.read_csv('data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv',dtype=str,keep_default_na=False)
checks=[('400317001393','DUPONT CIRCLE PHARMACY','20036','Bd401980ff7d6','B6e2cf4b4db9d'),('931315000152',"SHAW'S TAVERN",'20001','B0c7569c3635f','B41fe2cff0b01'),('39503848','LINCOLN HOUSE RESTAURANT','20004','Bd39cb9667ce8','B0998eaa13fd7')]
evidence=[]
for number,name,zip_code,old_id,new_id in checks:
 pair=[]
 for label,frame,eid in [('july',old,old_id),('september',new,new_id)]:
  rows=frame[frame.CUSTOMERNUMBER.eq(number)&frame.LICENSESTATUS.eq('Active')&frame.LICENSETYPE.eq('Business License')]
  assert len(rows)==1,(name,label,len(rows))
  r=rows.iloc[0];selected=r.ENTITYTRADENAME or r.ENTITYNAME
  assert selected==name,(name,selected)
  parsed=b.parse_premise_address(r.PREMISEADDRESS);assert parsed[3]==zip_code
  derived=assign_entity_ids(pd.DataFrame([{'registered_name':selected,'address_line1':parsed[0]}]),'B')[0]
  assert derived==eid,(eid,derived)
  pair.append({'snapshot':label,'name':selected,'premise':r.PREMISEADDRESS,'parsed_address':parsed[0],'zip':parsed[3],'activity':r.BUSINESSACTIVITY,'status':r.LICENSESTATUS,'id':derived})
 if pair[0]['activity']!=pair[1]['activity']:print('ACTIVITY TEXT DIFFERENCE REQUIRING OWNER CLARIFICATION:',pair[0]['activity'],pair[1]['activity'])
 evidence.append(pair)
(out/'adjudication_verified.json').write_text(json.dumps(evidence,indent=2))
ref=pd.read_csv('data/reference/dc_businesses.csv',dtype=str,keep_default_na=False)
blob=subprocess.check_output(['git','show','HEAD:data/reference/dc_businesses.csv'])
assert blob==Path('data/reference/dc_businesses.csv').read_bytes();(out/'rollback.csv').write_bytes(blob)
ref[~ref.entity_id.str.startswith('B')].to_csv(out/'base.csv',index=False)
b.REFERENCE_PATH=out/'base.csv'
candidate,stats=b.build_reference('data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv')
candidate.to_csv(out/'candidate.csv',index=False)
(out/'candidate_stats.json').write_text(json.dumps(stats,indent=2))
print(json.dumps(evidence,indent=2));print(stats)
