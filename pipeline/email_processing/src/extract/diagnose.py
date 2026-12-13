"""Diagnose E2 errors on train sender families only (synthetic data)."""
import csv,json,collections
from pathlib import Path
from .fields import extract_fields

def diagnose(dataset='data/email_processing/synthetic/stage5_v010_50_final', split_file='data/labels/splits_family.csv', top_templates=5):
    base=Path(dataset); split={r['sender_family_id']:r['split'] for r in csv.DictReader(open(split_file,encoding='utf8'))}
    labels={r['email_id']:r for r in csv.DictReader(open(base/'gt_emails.csv',encoding='utf8'))}; txns={r['email_id']:r for r in csv.DictReader(open(base/'gt_transactions.csv',encoding='utf8'))}
    errors=[]; family=collections.Counter(); total=collections.Counter(); template=collections.defaultdict(collections.Counter)
    email_rows=map(json.loads,open(base/'emails.jsonl',encoding='utf8'))
    for email in email_rows:
        eid=email['message_id']; gt=labels.get(eid); truth=txns.get(eid)
        if not gt or not truth or split.get(gt['sender_family_id'])!='train': continue
        pred=extract_fields(email); expected={'amount':int(truth['amount_paise']),'date':truth['txn_date'],'direction':truth['direction'],'merchant':truth['merchant_norm']}; actual={'amount':pred.get('amount_paise') if pred else None,'date':pred.get('txn_date') if pred else None,'direction':pred.get('direction') if pred else None,'merchant':pred.get('merchant_norm') if pred else None}
        for f,v in expected.items():
            total[(gt['sender_family_id'],f)]+=1
            if actual[f]!=v:
                family[(gt['sender_family_id'],f)]+=1; template[(gt['template_id'],f)]['fail']+=1; template[(gt['template_id'],f)]['total']+=1
                if len(errors)<10000: errors.append({'email':email,'field':f,'expected':v,'actual':actual[f],'template_id':gt['template_id'],'family':gt['sender_family_id']})
            else: template[(gt['template_id'],f)]['total']+=1
    rates={f'{fam}:{field}':{'failures':n,'total':total[(fam,field)],'rate':n/total[(fam,field)]} for (fam,field),n in sorted(family.items())}
    tops={}
    for field in ('direction','merchant','amount','date'):
        ranked=sorted(((tid,c['fail']/c['total'],c['fail'],c['total']) for (tid,f),c in template.items() if f==field),key=lambda x:(-x[1],x[0]))[:top_templates]
        tops[field]=[]
        for tid,rate,n,den in ranked:
            ex=[e for e in errors if e['template_id']==tid and e['field']==field][:3]
            tops[field].append({'template_id':tid,'failure_rate':rate,'failures':n,'total':den,'examples':[{'field':e['field'],'expected':e['expected'],'actual':e['actual'],'body_text':e['email']['body_text']} for e in ex]})
    return {'source':'synthetic train families only','family_failure_rates':rates,'top_templates':tops}

if __name__=='__main__':
    result=diagnose(); Path('results/e2_diagnosis.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps(result,indent=2,ensure_ascii=False))
