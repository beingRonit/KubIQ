import pickle,time
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import ComplementNB
from scipy.sparse import hstack,csr_matrix
from pipeline.email_processing.src.models.classify import classify_email,_features

def _model(path):
    texts=['payment debited Rs 100','bill paid transaction','sale offer 20% off','monthly statement due']
    word=TfidfVectorizer(ngram_range=(1,2)).fit(texts); char=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5)).fit(texts)
    X,_,_=_features(texts,word,char); model=ComplementNB().fit(X,[1,1,0,0])
    with open(path,'wb') as f:pickle.dump({'word':word,'char':char,'model':model,'threshold':.5},f)

def test_classifier_roundtrip_edge_cases_and_latency(tmp_path):
    path=tmp_path/'e1.pkl';_model(path); emails=[{}, {'body_text':'x'*50000},{'subject':'₹ भुगतान','body_text':'café débité'}, {'body_text':'<html><body>payment Rs 2 paid</body></html>'}]
    first=[classify_email(e,path) for e in emails]
    with open(path,'rb') as f: b=pickle.load(f)
    with open(tmp_path/'round.pkl','wb') as f:pickle.dump(b,f)
    assert first==[classify_email(e,tmp_path/'round.pkl') for e in emails]
    assert all(isinstance(v,bool) and isinstance(p,float) for v,p in first)
    samples=[]
    for _ in range(100):
        t=time.perf_counter();classify_email(emails[-1],path);samples.append((time.perf_counter()-t)*1000)
    samples.sort(); assert samples[49]<200 and samples[94]<200


def test_classifier_uses_versioned_active_manifest_without_changing_call_shape(tmp_path,monkeypatch):
    import pipeline.email_processing.src.models.classify as classifier
    monkeypatch.chdir(tmp_path)
    model=tmp_path/'models'/'e1_v2.pkl';model.parent.mkdir(parents=True);_model(model)
    manifest=tmp_path/'src'/'models'/'e1_model_manifest.json';manifest.parent.mkdir(parents=True)
    manifest.write_text('{"active_model":"models/e1_v2.pkl","experiment":"E1_v2"}',encoding='utf-8')
    monkeypatch.setattr(classifier,'MODEL_MANIFEST_PATH',manifest)
    email={'subject':'payment debited Rs 100','body_text':'paid successfully'}
    assert classify_email(email)==classify_email(email,model)
    assert isinstance(classify_email(email)[0],bool)
