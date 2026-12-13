"""Leakage-aware two-stage E1 run."""
import csv,json,re,pickle
from pathlib import Path
import numpy as np
from scipy.sparse import hstack,csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import ComplementNB
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import precision_recall_fscore_support,confusion_matrix,f1_score
from pipeline.email_processing.src.models.classify import FLAGS
from pipeline.email_processing.src.eval.metrics_writer import write_metric

def _meta(ds,sp):
    lab=list(csv.DictReader(open(Path(ds)/'gt_emails.csv',encoding='utf8'))); groups={r['sender_family_id']:r['split'] for r in csv.DictReader(open(sp,encoding='utf8'))};return lab,groups
def _load(ds,ids):
    out={}
    for line in open(Path(ds)/'emails.jsonl',encoding='utf8'):
        m=re.search(r'"message_id"\s*:\s*"([^"]+)"',line)
        if m and m.group(1) in ids:out[m.group(1)]=json.loads(line)
    return out
def _fitvec(texts,old=False):
    w=TfidfVectorizer(ngram_range=(1,2),max_features=50000,min_df=2,sublinear_tf=True).fit(texts)
    if old:return w,None
    c=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),max_features=50000,min_df=2,sublinear_tf=True).fit(texts);return w,c
def _matrix(texts,w,c):
    a=w.transform(texts)
    if c is None:return a
    return hstack([a,c.transform(texts),csr_matrix([[int(bool(p.search(t))) for p in FLAGS] for t in texts])],format='csr')
def _met(y,p):
    pr,rc,f,s=precision_recall_fscore_support(y,p,labels=[0,1],zero_division=0);return {'precision':pr.tolist(),'recall':rc.tolist(),'f1':f.tolist(),'macro_f1':float(f.mean()),'confusion_matrix':confusion_matrix(y,p,labels=[0,1]).tolist(),'support':s.tolist()}
def select_validation(ds='data/email_processing/synthetic/stage5_v010_50_final',sp='data/labels/splits_family.csv'):
    labels,g=_meta(ds,sp);tr=[r for r in labels if g.get(r['sender_family_id'])=='train'];va=[r for r in labels if g.get(r['sender_family_id'])=='validation'];test_ids={r['email_id'] for r in labels if g.get(r['sender_family_id'])=='test'}
    rec=_load(ds,{r['email_id'] for r in tr+va});assert set(rec).isdisjoint(test_ids)
    text=lambda rs:[rec[r['email_id']]['subject']+' '+rec[r['email_id']]['body_text'] for r in rs]
    y=[int(r['is_transaction']) for r in tr];yv=np.array([int(r['is_transaction']) for r in va]); comparisons={};save={}
    for name,model,old in [('ComplementNB_old',ComplementNB(),True),('ComplementNB',ComplementNB(),False),('LogisticRegression',LogisticRegression(class_weight='balanced',max_iter=1000,random_state=42),False),('LinearSVC',CalibratedClassifierCV(LinearSVC(class_weight='balanced',random_state=42),cv=3),False)]:
        w,c=_fitvec(text(tr),old);X=_matrix(text(tr),w,c);V=_matrix(text(va),w,c);model.fit(X,y);prob=model.predict_proba(V)[:,1];opts=[(f1_score(yv,prob>=t,average='macro'),float(t)) for t in np.arange(.05,1,.05)];_,th=max(opts);pred=(prob>=th).astype(int);comparisons[name]={**_met(yv,pred),'threshold':th}; save[name]=(model,w,c,pred)
        feasible=[]
        for t in np.arange(.05,1,.05):
            p=(prob>=t).astype(int);rc=precision_recall_fscore_support(yv,p,labels=[0,1],zero_division=0)[1]
            if rc[1]>=.95:feasible.append((float(rc[0]),float(t)))
        comparisons[name]['threshold_max_negative_recall_positive_ge_095']=max(feasible) if feasible else None
    best=max(('ComplementNB','LogisticRegression','LinearSVC'),key=lambda n:comparisons[n]['macro_f1']);model,w,c,pred=save[best]
    errors={}
    for i,r in enumerate(va):
        if int(r['is_transaction'])==0 and pred[i]:errors.setdefault(r['template_id'],rec[r['email_id']])
    cfg={'source':'synthetic_validation','seed':42,'features':'word 1-2 + char_wb 3-5 + structural flags','families':{s:len([x for x in set(g.values()) if x==s]) for s in ('train','validation','test')},'n_train':len(tr),'n_validation':len(va),'models':comparisons,'chosen_model':best,'chosen_threshold':comparisons[best]['threshold'],'config_frozen':True,'test_families_loaded':False,'false_positive_negative_templates':[{'template_id':k,'subject':v['subject'],'body_text':v['body_text'],'verdict':'template wording overlaps transaction confirmations; no safe one-line fix identified'} for k,v in list(errors.items())[:5]]}
    Path('results').mkdir(exist_ok=True);Path('results/e1_validation.json').write_text(json.dumps(cfg,indent=2,ensure_ascii=False)+'\n',encoding='utf8');print(json.dumps(cfg,indent=2,ensure_ascii=False));return cfg
def run_test_once(ds='data/email_processing/synthetic/stage5_v010_50_final',sp='data/labels/splits_family.csv'):
    lock=Path('results/e1_test.lock')
    if lock.exists():raise RuntimeError('E1 test lock exists; refusing rerun')
    cfg=json.load(open('results/e1_validation.json',encoding='utf8'));assert cfg['config_frozen'];labels,g=_meta(ds,sp);tr=[r for r in labels if g.get(r['sender_family_id']) in ('train','validation')];te=[r for r in labels if g.get(r['sender_family_id'])=='test'];allids={r['email_id'] for r in tr};rec=_load(ds,allids);tx=[rec[r['email_id']]['subject']+' '+rec[r['email_id']]['body_text'] for r in tr];y=[int(r['is_transaction']) for r in tr];name=cfg['chosen_model'];old=name=='ComplementNB_old';w,c=_fitvec(tx,old);X=_matrix(tx,w,c);models={'ComplementNB_old':ComplementNB(),'ComplementNB':ComplementNB(),'LogisticRegression':LogisticRegression(class_weight='balanced',max_iter=1000,random_state=42),'LinearSVC':CalibratedClassifierCV(LinearSVC(class_weight='balanced',random_state=42),cv=3)};m=models[name].fit(X,y);pickle.dump({'word':w,'char':c,'model':m,'threshold':cfg['chosen_threshold'],'model_name':name},open('pipeline/email_processing/models/e1.pkl','wb'))
    # Test split is loaded only after frozen config and refit.
    test=_load(ds,{r['email_id'] for r in te});Xt=_matrix([test[r['email_id']]['subject']+' '+test[r['email_id']]['body_text'] for r in te],w,c);pred=(m.predict_proba(Xt)[:,1]>=cfg['chosen_threshold']).astype(int);raw={'source':'synthetic_test','n':len(te),'families':len({r['sender_family_id'] for r in te}),'metrics':_met([int(r['is_transaction']) for r in te],pred),'note':'rerun after writer failure; config frozen beforehand'}
    Path('results/e1_test_raw.json').write_text(json.dumps(raw,indent=2)+'\n');print(json.dumps(raw,indent=2),flush=True);write_metric('E1','synthetic_test',raw);lock.write_text('complete\n');return raw
