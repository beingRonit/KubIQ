"""Agreement calculations; never interpret synthetic results as human evidence."""
from collections import Counter
import csv
def fleiss_kappa(ratings):
    if not ratings: raise ValueError('at least one item required')
    n=len(ratings[0])
    if n<2 or any(len(row)!=n for row in ratings): raise ValueError('equal ratings from at least two annotators required')
    cats=sorted({v for row in ratings for v in row})
    if len(cats)<2: return 1.0
    p={c:sum(row.count(c) for row in ratings)/(len(ratings)*n) for c in cats}
    observed=sum((sum(v*(v-1) for v in Counter(row).values())/(n*(n-1))) for row in ratings)/len(ratings)
    expected=sum(v*v for v in p.values())
    return 1.0 if expected==1 else (observed-expected)/(1-expected)

def agreement_report(frames, field='category'):
    if len(frames)<2: raise ValueError('at least two annotators required')
    maps=[{r['email_id']:r[field] for r in rows if r.get(field)} for rows in frames]
    ids=set.intersection(*(set(m) for m in maps))
    if not ids: raise ValueError('no complete shared items')
    ratings=[[m[i] for m in maps] for i in sorted(ids)]
    total=len(ids); exact=sum(len(set(r))==1 for r in ratings)
    cats=sorted({v for row in ratings for v in row})
    cat_agree={c:sum(all(x==c for x in row) for row in ratings)/total for c in cats}
    return {'items':total,'exact_agreement':exact/total,'fleiss_kappa':fleiss_kappa(ratings),'category_exact_agreement':cat_agree,'disagreements':[i for i,row in zip(sorted(ids),ratings) if len(set(row))>1]}

def read_annotation_files(paths):
    if len(paths)!=3: raise ValueError('exactly three independent annotator files are required')
    frames=[]; owners=[]
    for path in paths:
        with open(path,encoding='utf-8',newline='') as f: rows=list(csv.DictReader(f))
        if not rows or not {'email_id','labeller','is_transaction','category'}<=set(rows[0]): raise ValueError('annotation CSV missing required columns or rows')
        ids=[r['email_id'] for r in rows]
        if len(ids)!=len(set(ids)): raise ValueError('duplicate email_id in annotator file')
        labels={r['labeller'] for r in rows}
        if len(labels)!=1: raise ValueError('each file must contain exactly one labeller')
        allowed={'Groceries','Food','Travel','Shopping','Utilities','Subscriptions','EMI_Loan','Health','Other','Transfer'}
        if any(r.get('category') and r['category'] not in allowed for r in rows): raise ValueError('invalid category label')
        owners.extend(labels); frames.append(rows)
    if len(set(owners))!=3: raise ValueError('annotator identities must be distinct')
    return frames

def write_agreement_report(paths, out_path, source='real'):
    frames=read_annotation_files(paths)
    eligible=[]
    for frame in frames:
        eligible.append([r for r in frame if r.get('uncertain')!='1' and r.get('is_transaction')=='1' and r.get('category')])
    report=agreement_report(eligible,'category')
    ids=[{r['email_id'] for r in f} for f in frames]
    complete_ids=set.intersection(*[{r['email_id'] for r in f} for f in eligible])
    report.update({'source':source,'annotators':3,'rows_per_annotator':[len(x) for x in frames], 'incomplete_or_missing_by_annotator':[len(set.union(*ids)-x) for x in ids], 'excluded_uncertain':[sum(r.get('uncertain')=='1' for r in f) for f in frames], 'excluded_non_transactions':[sum(r.get('is_transaction')!='1' for r in f) for f in frames], 'eligible_shared_items':len(complete_ids)})
    import json
    from pathlib import Path
    Path(out_path).parent.mkdir(parents=True,exist_ok=True);Path(out_path).write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report
