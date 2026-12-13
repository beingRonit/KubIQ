"""E1 grouped email classifier; model selection uses validation families only."""
from pathlib import Path
import csv,json,pickle,re,time
import numpy as np
from scipy.sparse import hstack,csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import ComplementNB
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import precision_recall_fscore_support,confusion_matrix,f1_score

FLAGS=(re.compile(r'(?i)(?:INR|Rs\.?|₹)\s*[\d,]+'),re.compile(r'(?i)\b(?:ref|utr|txn\s*id)\b'),re.compile(r'(?i)\b(?:debited|credited|paid|received|refund|emi)\b'),re.compile(r'(?i)\b(?:otp|one.time.password|verification code)\b'),re.compile(r'(?i)\b(?:due|reminder|offer|sale|statement)\b'),re.compile(r'(?i)\b\d+%\s*off\b'),re.compile(r'(?i)https?://|www\.'))
MODEL_MANIFEST_PATH=Path(__file__).with_name('e1_model_manifest.json')
def _features(texts,word=None,char=None,fit=False):
    if fit:
        word=TfidfVectorizer(ngram_range=(1,2),max_features=50000,min_df=2,sublinear_tf=True).fit(texts)
        char=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),max_features=50000,min_df=2,sublinear_tf=True).fit(texts)
    x=hstack([word.transform(texts),char.transform(texts),csr_matrix([[int(bool(p.search(t))) for p in FLAGS] for t in texts])],format='csr')
    return x,word,char
REPO_ROOT=Path(__file__).resolve().parents[4]
FALLBACK_MODEL_PATH=REPO_ROOT / "pipeline" / "email_processing" / "models" / "e1_v2.pkl"

def _active_model_path():
    """Resolve the artifact named by the versioned manifest, else the repo default.

    Manifest entries are repo-relative (``models/e1_v2.pkl``). They are resolved
    against the working directory first so an operator can pin a model for one
    run, then against the repository root so the backend still finds the artifact
    when it is started from another directory.
    """
    manifest = MODEL_MANIFEST_PATH
    if manifest.exists():
        try:
            active = json.loads(manifest.read_text(encoding='utf-8')).get('active_model')
        except (OSError, ValueError):
            active = None
        if active:
            candidate = Path(active)
            if candidate.is_absolute():
                return candidate
            from_cwd = Path.cwd() / candidate
            if from_cwd.exists():
                return from_cwd
            from_repo = REPO_ROOT / candidate
            if from_repo.exists():
                return from_repo
            return candidate
    return FALLBACK_MODEL_PATH

def classify_email(email,model_path=None):
    # The manifest selects the active artifact for the default and for the
    # historical 'pipeline/email_processing/models/e1.pkl' sentinel; an explicit path always overrides it.
    if model_path is None or model_path == 'pipeline/email_processing/models/e1.pkl':
        model_path = _active_model_path()
    with open(model_path,'rb') as f:b=pickle.load(f)
    text=str(email.get('subject',''))+' '+str(email.get('body_text',''))
    if b.get('legacy') or b.get('char') is None:X=b['word'].transform([text])
    else:X,_,_=_features([text],b['word'],b['char'])
    prob=float(b['model'].predict_proba(X)[0,1]);return bool(prob>=b['threshold']),prob
def _metrics(y,p):
    pr,re,f,s=precision_recall_fscore_support(y,p,labels=[0,1],zero_division=0)
    return {'precision':pr.tolist(),'recall':re.tolist(),'f1':f.tolist(),'macro_f1':float(f.mean()),'confusion_matrix':confusion_matrix(y,p,labels=[0,1]).tolist(),'support':s.tolist()}
def train_e1(dataset='data/email_processing/synthetic/stage5_v010_50_final',splits='data/labels/splits_family.csv',out='results'):
    base=Path(dataset); labels=list(csv.DictReader(open(base/'gt_emails.csv',encoding='utf8'))); split={r['sender_family_id']:r['split'] for r in csv.DictReader(open(splits,encoding='utf8'))}; wanted={r['email_id']:r for r in labels if split.get(r['sender_family_id']) in ('train','validation')}
    # Read only train/validation bodies for model selection.
    emails={}
    for line in open(base/'emails.jsonl',encoding='utf8'):
        row=json.loads(line)
        if row['message_id'] in wanted:emails[row['message_id']]=row
    rows=[(emails[r['email_id']],int(r['is_transaction']),split[r['sender_family_id']],r['template_id'],r['sender_family_id']) for r in labels if r['email_id'] in emails]
    train=[x for x in rows if x[2]=='train']; val=[x for x in rows if x[2]=='validation']; test_labels=[r for r in labels if split.get(r['sender_family_id'])=='test']
    texts=[x[0]['subject']+' '+x[0]['body_text'] for x in train]; y=[x[1] for x in train]; X,w,c=_features(texts,fit=True); xv=w.transform([x[0]['subject']+' '+x[0]['body_text'] for x in val]); xv=hstack([xv,c.transform([x[0]['subject']+' '+x[0]['body_text'] for x in val]),csr_matrix([[int(bool(p.search(x[0]['subject']+' '+x[0]['body_text']))) for p in FLAGS] for x in val])],format='csr'); yv=[x[1] for x in val]
    models={'ComplementNB':ComplementNB(),'LogisticRegression':LogisticRegression(class_weight='balanced',max_iter=1000,random_state=42),'LinearSVC':CalibratedClassifierCV(LinearSVC(class_weight='balanced',random_state=42),cv=3)}; comparisons={}; thresholds={}; val_preds={}
    for name,m in models.items():
        m.fit(X,y); prob=m.predict_proba(xv)[:,1]; options=[(f1_score(yv,prob>=t,average='macro'),t) for t in np.arange(.05,1,.05)]; macro,threshold=max(options); thresholds[name]=float(threshold);pred=(prob>=threshold).astype(int); comparisons[name]=_metrics(yv,pred);comparisons[name]['threshold']=float(threshold);val_preds[name]=pred
    best=max(comparisons,key=lambda k:comparisons[k]['macro_f1']); threshold=thresholds[best]
    chosen=models[best]; val_prob=chosen.predict_proba(xv)[:,1]; alt=[t for t in np.arange(.05,1,.05) if precision_recall_fscore_support(yv,(val_prob>=t).astype(int),labels=[0,1],zero_division=0)[1][1]>=.95]; alt_threshold=max(alt) if alt else None
    errors=[]
    for i,x in enumerate(val):
        if x[1]==0 and val_preds[best][i]==1: errors.append((x[3],x[0]))
    by={}
    for tid,e in errors:by.setdefault(tid,e)
    # Refit selected classifier and vectorizers on train+validation; then test is scored once below.
    combined=train+val; alltext=[x[0]['subject']+' '+x[0]['body_text'] for x in combined]; Xall,w,c=_features(alltext,fit=True); final=models[best]
    final.fit(Xall,[x[1] for x in combined]); Path('pipeline/email_processing/models').mkdir(exist_ok=True);Path(out).mkdir(parents=True,exist_ok=True)
    with open('pipeline/email_processing/models/e1.pkl','wb') as f:pickle.dump({'word':w,'char':c,'model':final,'threshold':threshold,'model_name':best},f)
    # Only now read test-family bodies and labels for the single final evaluation.
    test_ids={r['email_id'] for r in test_labels}; test_emails={}
    for line in open(base/'emails.jsonl',encoding='utf8'):
        row=json.loads(line)
        if row['message_id'] in test_ids:test_emails[row['message_id']]=row
    test=[(test_emails[r['email_id']],int(r['is_transaction']),r['template_id'],r['sender_family_id']) for r in test_labels if r['email_id'] in test_emails]
    # One final held-out test evaluation; never used for model/threshold selection.
    tt=[x[0]['subject']+' '+x[0]['body_text'] for x in test]; Xt,_,_=_features(tt,w,c); ptest=(final.predict_proba(Xt)[:,1]>=threshold).astype(int); test_metrics=_metrics([x[1] for x in test],ptest)
    result={'experiment':'E1','source':'synthetic_test','seed':42,'feature_set':'word TF-IDF 1-2 + char_wb 3-5 + seven structural flags','selection':'validation macro-F1; test excluded until one final evaluation','split_family_counts':{'train':len({x[4] for x in train}),'validation':len({x[4] for x in val}),'test':len({x[3] for x in test})},'validation_models':comparisons,'chosen_model':best,'chosen_threshold':threshold,'alternative_threshold_negative_recall_positive_recall_at_least_0.95':float(alt_threshold) if alt_threshold is not None else None,'validation_negative_recall_before':0.2933,'validation_negative_recall_after':comparisons[best]['recall'][0],'validation_false_positive_templates':[{'template_id':k,'example_subject':e['subject'],'example_body':e['body_text']} for k,e in sorted(by.items(),key=lambda z:-sum(x[0]==z[0] for x in errors))[:5]],'test_n':len(test),'test_metrics':test_metrics}
    metrics_path=Path(out)/'metrics.json'
    try: prior=json.loads(metrics_path.read_text(encoding='utf8')) if metrics_path.exists() and metrics_path.stat().st_size else {}
    except json.JSONDecodeError: prior={}
    prior['E1']=result
    metrics_path.write_text(json.dumps(prior,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    return result
