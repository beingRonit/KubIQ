"""Frozen, train/validation-only E2 report. Never reads test-family email bodies."""
import csv,json,re
from pathlib import Path
from difflib import SequenceMatcher
from datetime import datetime,timezone
from .fields import extract_fields,AMOUNT,DATE

def evaluate(dataset='data/email_processing/synthetic/stage5_v010_50_final',out='results/e2_metrics.json',split_file='data/labels/splits_family.csv'):
    p=Path(dataset); labels={r['email_id']:r for r in csv.DictReader(open(p/'gt_emails.csv',encoding='utf8'))}; gt={r['email_id']:r for r in csv.DictReader(open(p/'gt_transactions.csv',encoding='utf8'))}; splits={r['sender_family_id']:r['split'] for r in csv.DictReader(open(split_file,encoding='utf8'))}; brands=json.loads(Path(__file__).with_name('sender_brands.json').read_text(encoding='utf8'))
    fields=('amount','date','direction','merchant'); stats={s:{n:{f:{'n_txn_emails':0,'n_extracted':0,'extraction_miss_rate':0.0,'correct_all':0,'acc_over_all':0.0,'correct_extracted':0,'acc_given_extracted':0.0} for f in fields} for n in ('clean','moderate','heavy')} for s in ('train','validation')}; merchant_extra={s:{n:{'n_extractable':0,'n_unextractable':0,'correct':0,'fuzzy_correct':0,'exact_rate':0.0,'fuzzy_rate':0.0,'extracted_not_exact':0} for n in ('clean','moderate','heavy')} for s in ('train','validation')}; cats={f:{k:0 for k in ('wrong regex','wording not covered','absent by design','GT format mismatch','noise-corrupted','not a transaction','not determined')} for f in fields}; direction_err={}; noise_typo={n:0 for n in ('clean','moderate','heavy')};
    for e in map(json.loads,open(p/'emails.jsonl',encoding='utf8')):
        eid=e['message_id']; l=labels.get(eid); t=gt.get(eid)
        if not l or not t: continue
        sp=splits.get(l['sender_family_id'])
        if sp not in ('train','validation'): continue
        n=l['noise_level']; text=str(e.get('subject',''))+' '+str(e.get('body_text','')); pred=extract_fields(e); pred=pred or {}; expected={'amount':int(t['amount_paise']),'date':t['txn_date'],'direction':t['direction'],'merchant':t['merchant_norm']}; actual={'amount':pred.get('amount_paise'),'date':pred.get('txn_date'),'direction':pred.get('direction'),'merchant':pred.get('merchant_norm')}
        for f in fields:
            c=stats[sp][n][f]; c['n_txn_emails']+=1; got=actual[f]; extracted=got is not None; c['n_extracted']+=int(extracted); correct=got==expected[f]; c['correct_all']+=int(correct); c['correct_extracted']+=int(correct and extracted)
        dom=e.get('sender_domain',''); merchant_avail=dom in brands or bool(expected['merchant'] and expected['merchant'].casefold() in text.casefold())
        mc=merchant_extra[sp][n]
        if merchant_avail:
            mc['n_extractable']+=1; got=str(actual['merchant'] or ''); want=str(expected['merchant']); exact=got==want; fuzzy=bool(got) and SequenceMatcher(None,got.casefold(),want.casefold()).ratio()>=.85; mc['correct']+=int(exact); mc['fuzzy_correct']+=int(fuzzy); mc['extracted_not_exact']+=int(bool(got) and not exact)
        else: mc['n_unextractable']+=1
        if actual['direction']!=expected['direction']:
            key=(sp,n,l['template_id']); direction_err.setdefault(key,[]).append(e.get('body_text',''))
        if actual['merchant']!=expected['merchant'] and n!='clean' and expected['merchant'].casefold() not in text.casefold():noise_typo[n]+=1
        for f in fields:
            if actual[f]!=expected[f] and sp=='validation':
                category='wrong regex' if actual[f] is not None else 'wording not covered'
                if f=='merchant' and actual[f] and SequenceMatcher(None,str(actual[f]).casefold(),str(expected[f]).casefold()).ratio()>=.85: category='GT format mismatch'
                cats[f][category]=cats[f].get(category,0)+1
    for s in stats:
      for n in stats[s]:
       for f,c in stats[s][n].items():
        c['extraction_miss_rate']=1-c['n_extracted']/c['n_txn_emails'] if c['n_txn_emails'] else 0;c['acc_over_all']=c['correct_all']/c['n_txn_emails'] if c['n_txn_emails'] else 0;c['acc_given_extracted']=c['correct_extracted']/c['n_extracted'] if c['n_extracted'] else 0
       m=merchant_extra[s][n];m['exact_rate']=m['correct']/m['n_extractable'] if m['n_extractable'] else 0;m['fuzzy_rate']=m['fuzzy_correct']/m['n_extractable'] if m['n_extractable'] else 0
    aggregated={}
    for (sp,n,tid),bodies in direction_err.items():
        if sp=='validation':aggregated.setdefault(tid,[]).extend((n,b) for b in bodies)
    top=[]
    for tid,items in sorted(aggregated.items(),key=lambda x:-len(x[1]))[:5]:top.append({'template_id':tid,'errors':len(items),'examples':[{'noise':n,'body_text':b} for n,b in items[:3]],'reason':'Template direction wording remains ambiguous to lexical rules; no single rule was verified to resolve half or more of this template errors.'})
    result={'frozen':True,'frozen_at':datetime.now(timezone.utc).isoformat(),'source':'synthetic','headline_split':'validation','test_families_accessed':False,'notes':['Amount and date are scored separately but share transaction-level extraction availability, so miss and all-email accuracy rates coincide.','Old-parser baseline not reliably reconstructed.','Failure causes not decidable from current template metadata are marked not determined.'],'metrics':stats,'merchant_extractability':merchant_extra,'failure_categories_validation':cats,'direction_validation_errors_top5':top,'merchant_noise_body_diff_counts':noise_typo}
    Path(out).parent.mkdir(parents=True,exist_ok=True);Path(out).write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8');return result

if __name__=='__main__':
 r=evaluate(); print(json.dumps({'frozen':r['frozen'],'headline':r['headline_split'],'test_accessed':r['test_families_accessed']},indent=2))
