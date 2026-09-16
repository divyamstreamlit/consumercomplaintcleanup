from pathlib import Path
import pandas as pd,json
from scripts import build_reference_from_bbl as b
out=Path('/tmp/task11-adoption');ref=pd.read_csv('data/reference/dc_businesses.csv',dtype=str,keep_default_na=False)
c,stats=b.build_reference('data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv',replace_bbl=True)
c.to_csv(out/'candidate.csv',index=False)
ri=set(ref.entity_id);ci=set(c.entity_id)
summary={'production_stats':stats,'candidate_prefixes':c.entity_id.str[0].value_counts().to_dict(),'surviving':len(ri&ci),'vanished':len(ri-ci),'new':len(ci-ri)}
for tag,frame,ids in [('vanished',ref,ri-ci),('new',c,ci-ri)]:frame[frame.entity_id.isin(ids)].to_csv(out/(tag+'.csv'),index=False)
j=ref.merge(c,on='entity_id',suffixes=('_old','_new'));changes=j[j.address_line1_old!=j.address_line1_new];changes.to_csv(out/'surviving_address_changes.csv',index=False);summary['surviving_address_text_changes']=len(changes)
missing=[]
for suite in ['data/synthetic/eval_dirty_cases_1.csv','data/synthetic/eval_dirty_cases_2.csv','data/synthetic/eval_dirty_cases_3.csv','data/synthetic/adversarial_cases_codex_3_address_alternates.csv','data/eval/cluster_labels_v1.csv']:
 l=pd.read_csv(suite,dtype=str,keep_default_na=False);col='expected_entity_id' if 'expected_entity_id' in l else 'true_location_entity_id';key='complaint_id' if 'complaint_id' in l else 'row_id'
 for _,r in l[l[col].ne('')&~l[col].isin(ci)].iterrows():missing.append({'label_set':Path(suite).name,'row_id':r[key],'entity_id':r[col]})
m=pd.DataFrame(missing);m.to_csv(out/'missing_label_ids.csv',index=False);summary['missing_labels']=m.groupby('label_set').agg(rows=('entity_id','size'),ids=('entity_id','nunique')).to_dict('index')
(out/'census.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2));print(m[m.label_set.str.startswith('adversarial')].to_string(index=False))
