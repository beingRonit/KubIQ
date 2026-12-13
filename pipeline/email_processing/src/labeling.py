"""Small CSV helpers for independent KubIQ email annotation."""
from pathlib import Path
import csv, json, random, re
import pandas as pd

FIELDS = ['email_id','labeller','is_transaction','direction','amount_rupees','currency','txn_date','merchant_norm','category','txn_type','uncertain','multi_txn','date_ambiguous','notes']
CATEGORIES = {'Groceries','Food','Travel','Shopping','Utilities','Subscriptions','EMI_Loan','Health','Other','Transfer'}
TYPES = {'SALARY','OTHER_INCOME','PURCHASE','BILL','SUBSCRIPTION','EMI','REFUND','P2P_TRANSFER','SELF_TRANSFER','OTHER'}
DIRECTIONS = {'CREDIT','DEBIT'}

def blank_template(path, email_ids=(), labeller=''):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    if Path(path).exists(): raise FileExistsError(f'refusing to overwrite annotation file: {path}')
    with open(path,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader()
        for eid in email_ids: w.writerow({'email_id':eid,'labeller':labeller})

def validate_annotations(path):
    try: df=pd.read_csv(path,dtype=str,keep_default_na=False)
    except Exception as exc: return [f'invalid CSV: {type(exc).__name__}']
    errors=[]
    missing=set(FIELDS)-set(df.columns)
    if missing: return [f'missing columns: {sorted(missing)}']
    if df.duplicated(['email_id','labeller']).any(): errors.append('duplicate (email_id, labeller) records')
    for i,row in df.iterrows():
        n=i+2
        if not row.email_id or not row.labeller: errors.append(f'row {n}: email_id and labeller required')
        for flag in ('is_transaction','uncertain','multi_txn','date_ambiguous'):
            if row[flag] not in ('0','1'): errors.append(f'row {n}: invalid {flag}')
        if row.is_transaction=='0':
            if any(row[x] for x in ('direction','amount_rupees','currency','txn_date','merchant_norm','category','txn_type')): errors.append(f'row {n}: non-transaction fields must be empty')
        else:
            if not all(row[x] for x in ('direction','amount_rupees','currency','txn_date','merchant_norm','category','txn_type')): errors.append(f'row {n}: transaction fields required')
            if row.direction not in DIRECTIONS: errors.append(f'row {n}: invalid direction')
            if row.category not in CATEGORIES: errors.append(f'row {n}: invalid category')
            if row.txn_type not in TYPES: errors.append(f'row {n}: invalid txn_type')
            try: pd.to_datetime(row.txn_date,format='%Y-%m-%d',errors='raise')
            except Exception: errors.append(f'row {n}: invalid txn_date')
            try:
                from decimal import Decimal
                if Decimal(row.amount_rupees)<=0: raise ValueError()
            except Exception: errors.append(f'row {n}: invalid amount_rupees')
            if row.currency.upper() not in ('INR','USD','EUR','GBP'): errors.append(f'row {n}: unsupported currency')
            if row.txn_type in ('SALARY','OTHER_INCOME','REFUND') and row.direction!='CREDIT': errors.append(f'row {n}: txn_type requires CREDIT')
            if row.txn_type in ('PURCHASE','BILL','SUBSCRIPTION','EMI','P2P_TRANSFER','SELF_TRANSFER') and row.direction!='DEBIT': errors.append(f'row {n}: txn_type requires DEBIT')
            if row.txn_type in ('P2P_TRANSFER','SELF_TRANSFER') and row.category!='Transfer': errors.append(f'row {n}: transfer type requires Transfer category')
            if row.txn_type=='SALARY' and row.category!='Other': errors.append(f'row {n}: SALARY requires Other category')
            if row.uncertain=='1' and not row.notes.strip(): errors.append(f'row {n}: uncertainty reason required')
            if row.multi_txn=='1' and row.is_transaction!='1': errors.append(f'row {n}: multi_txn requires transaction')
        if re.search(r'(?i)[\w.+-]+@[\w.-]+\.[A-Z]{2,}|\b\d{10,}\b|\b(?:\+?\d[\d ()-]{8,}\d)\b|https?://',row.notes): errors.append(f'row {n}: notes may contain PII')
    return errors

def make_shared_subset(email_ids, out_dir, n=50, seed=42):
    ids=sorted(set(map(str,email_ids)))
    if len(ids)<n: raise ValueError(f'need at least {n} IDs')
    rng=random.Random(seed); rng.shuffle(ids); chosen=sorted(ids[:n])
    out=Path(out_dir); out.mkdir(parents=True,exist_ok=True)
    for labeller in ('A1','A2','A3'): blank_template(out/f'{labeller}_shared.csv',chosen,labeller)
    return chosen

def create_split(email_csv, out_csv, meta_json, seed=42, frozen=False):
    if frozen and Path(out_csv).exists(): raise FileExistsError(f'frozen split exists: {out_csv}')
    df=pd.read_csv(email_csv,dtype=str)
    group_col='sender_family_id' if 'sender_family_id' in df else 'sender_domain' if 'sender_domain' in df else None
    if group_col is None or 'email_id' not in df: raise ValueError('input requires email_id and sender_family_id or sender_domain')
    if df.email_id.duplicated().any(): raise ValueError('duplicate email_id values')
    groups=sorted(df[group_col].dropna().unique().tolist()); random.Random(seed).shuffle(groups)
    if len(groups)<2: raise ValueError('at least two sender groups required')
    ndev=max(1,round(len(groups)*.30)); dev=set(groups[:ndev])
    result=df[['email_id']].copy(); result['split']=df[group_col].map(lambda x:'dev' if x in dev else 'test')
    result.to_csv(out_csv,index=False)
    Path(meta_json).write_text(json.dumps({'seed':seed,'source':str(email_csv),'group':group_col,'ratios':{'dev':.30,'test':.70},'groups':{'dev':len(dev),'test':len(groups)-len(dev)},'email_rows':len(result)},indent=2)+'\n',encoding='utf-8')
    return result

def compare_annotations(paths):
    frames=[pd.read_csv(p,dtype=str,keep_default_na=False).set_index('email_id') for p in paths]
    common=set.intersection(*(set(x.index) for x in frames))
    fields=['is_transaction','direction','amount_rupees','txn_date','merchant_norm','category','txn_type']
    out=[]
    for eid in sorted(common):
        vals={f:[x.loc[eid,f] for x in frames] for f in fields}
        diff=[f for f,v in vals.items() if len(set(v))>1]
        if diff: out.append({'email_id':eid,'disagreements':';'.join(diff)})
    return out
