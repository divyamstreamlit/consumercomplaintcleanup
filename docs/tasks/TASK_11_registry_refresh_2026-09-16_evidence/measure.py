from pathlib import Path
import pandas as pd, json, hashlib
from scripts import build_reference_from_bbl as b
from src.entity_ids import assign_entity_ids
OUT=Path('/tmp/task11-evidence')
old=pd.read_csv('data/raw/DC_Basic_Business_Licenses.csv',dtype=str,keep_default_na=False,low_memory=False)
new=pd.read_csv('data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv',dtype=str,keep_default_na=False,low_memory=False)
ref=pd.read_csv('data/reference/dc_businesses.csv',dtype=str,keep_default_na=False)
housing={'Apartment','Bed and Breakfast','Boarding House','Cooperative Association','Hotel','Inn And Motel','Inn and Motel','One Family Rental','Rooming House','Short Term Rental','Two Family Rental','Vacation Rental','Short Term Vacation Rental Exemption'}
active=lambda d:d[(d.LICENSESTATUS=='Active')&(d.LICENSETYPE=='Business License')].copy()
o,n=active(old),active(new)
truth=o.LICENSESUBTYPE.isin(b.EXCLUDED_SUBTYPES); predicted=o.BUSINESSACTIVITY.isin(housing)
summary={'july_raw':len(old),'september_raw':len(new),'july_business':len(o),'september_business':len(n),'july_housing':int(truth.sum()),'july_activity_housing':int(predicted.sum()),'rental_admitted':int((truth&~predicted).sum()),'storefront_excluded':int((~truth&predicted).sum()),'september_housing':int(n.BUSINESSACTIVITY.isin(housing).sum())}
# Explicitly quarantine the eight unclassified September records; no category/name inference.
summary['september_unclassified_blank']=int(n.BUSINESSACTIVITY.eq('').sum())
parse_old=b.parse_premise_address
parse_new=lambda raw:parse_old(raw.rsplit(',',1)[0] if raw.rsplit(',',1)[-1].strip().upper()=='USA' else raw)
base=ref[~ref.entity_id.str.startswith('B')].copy()
d=base[base.entity_id.str.startswith('D')]
dkeys=set(d.registered_name.map(b._name_dedup_key)+'|'+d.address_line1.map(b._address_dedup_key))
def build(df, mask, parser):
 f=df[~mask & df.BUSINESSACTIVITY.ne('')].copy()
 f['registered_name']=f.ENTITYTRADENAME.where(f.ENTITYTRADENAME.ne(''),f.ENTITYNAME)
 f=f[f.registered_name.ne('')]
 parsed=f.PREMISEADDRESS.map(parser); f=f[parsed.notna()].copy(); parsed=parsed[parsed.notna()]
 for i,col in enumerate(['address_line1','city','state','zip']):f[col]=[x[i] for x in parsed]
 f['business_type']=f.BUSINESSACTIVITY
 f['_key']=f.registered_name.map(b._name_dedup_key)+'|'+f.address_line1.map(b._address_dedup_key)
 f=f.drop_duplicates('_key');f=f[~f._key.isin(dkeys)].copy()
 f.insert(0,'entity_id',assign_entity_ids(f,'B'))
 return pd.concat([base,f[ref.columns]],ignore_index=True)
a=build(o,truth,parse_old);c=build(o,predicted,parse_new);candidate=build(n,n.BUSINESSACTIVITY.isin(housing),parse_new)
candidate.to_csv(OUT/'dc_businesses_september_candidate.csv',index=False)
summary['july_ablation']={'old_rule_total':len(a),'new_rule_total':len(c),'old_only':sorted(set(a.entity_id)-set(c.entity_id)),'new_only':sorted(set(c.entity_id)-set(a.entity_id))}
for tag, frame in [('shipped',ref),('candidate',candidate)]:summary[tag]={'total':len(frame),'prefixes':frame.entity_id.str[0].value_counts().to_dict()}
ri=set(ref.entity_id);ci=set(candidate.entity_id)
summary.update(surviving=len(ri&ci),vanished=len(ri-ci),new=len(ci-ri))
for tag,ids in [('vanished',ri-ci),('new',ci-ri)]:
 (ref if tag=='vanished' else candidate).loc[lambda d:d.entity_id.isin(ids)].to_csv(OUT/f'{tag}.csv',index=False)
joined=ref.merge(candidate,on='entity_id',suffixes=('_old','_new'))
changed=joined[joined.address_line1_old!=joined.address_line1_new];changed.to_csv(OUT/'surviving_address_changes.csv',index=False);summary['surviving_address_changes']=len(changed)
# Candidate replacements sharing a normalized name are leads, not identity assertions.
v=ref[ref.entity_id.isin(ri-ci)].copy();v['_name']=v.registered_name.str.upper().str.strip()
nr=candidate[candidate.entity_id.isin(ci-ri)].copy();nr['_name']=nr.registered_name.str.upper().str.strip()
v.merge(nr,on='_name',suffixes=('_old','_new')).drop(columns='_name').to_csv(OUT/'same_name_replacement_leads.csv',index=False)
missing=[]
for p in [*map(lambda x:Path('data/synthetic')/(x+'.csv'),['eval_dirty_cases_1','eval_dirty_cases_2','eval_dirty_cases_3','adversarial_cases_codex_3_address_alternates']),Path('data/eval/cluster_labels_v1.csv')]:
 l=pd.read_csv(p,dtype=str,keep_default_na=False);col='expected_entity_id' if 'expected_entity_id' in l else 'true_location_entity_id'; rowcol='complaint_id' if 'complaint_id' in l else 'row_id'
 for _,r in l[l[col].ne('')&~l[col].isin(ci)].iterrows():missing.append({'label_set':p.name,'row_id':r[rowcol],'entity_id':r[col]})
pd.DataFrame(missing).merge(ref,on='entity_id',how='left').to_csv(OUT/'missing_label_ids.csv',index=False)
summary['missing_labels']=pd.DataFrame(missing).groupby('label_set').size().to_dict()
# Inspect the full new export for exact normalized published trade/legal names of lost Tier A IDs.
evidence=[]
for m in missing:
 if m['label_set']=='cluster_labels_v1.csv':continue
 r=ref[ref.entity_id==m['entity_id']].iloc[0]; key=b.normalize_name(r.registered_name)
 hits=new[new.ENTITYTRADENAME.map(b.normalize_name).eq(key)|new.ENTITYNAME.map(b.normalize_name).eq(key)]
 for _,h in hits.iterrows():evidence.append({**m,'registered_name_old':r.registered_name,'address_line1_old':r.address_line1,**h[['CUSTOMERNUMBER','LICENSESTATUS','LICENSETYPE','BUSINESSACTIVITY','PREMISEADDRESS','ENTITYNAME','ENTITYTRADENAME']].to_dict()})
pd.DataFrame(evidence).to_csv(OUT/'tier_a_source_evidence.csv',index=False)
(OUT/'summary.json').write_text(json.dumps(summary,indent=2))
print(json.dumps(summary,indent=2)); print(pd.DataFrame(missing).query("label_set != 'cluster_labels_v1.csv'").merge(ref,on='entity_id').to_string(index=False))
