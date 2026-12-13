"""Atomic metrics.json updates with corruption preservation."""
import json, os, shutil, tempfile
from pathlib import Path

class InvalidMetricsFile(ValueError): pass

def write_metric(experiment_id, split_name, payload, path='results/metrics.json'):
    target=Path(path); target.parent.mkdir(parents=True,exist_ok=True); data={}
    if target.exists():
        try:
            raw=target.read_text(encoding='utf-8')
            if not raw.strip(): raise ValueError('empty JSON')
            data=json.loads(raw)
            if not isinstance(data,dict): raise ValueError('root must be an object')
        except Exception as exc:
            backup=target.with_name('metrics.corrupt.bak')
            if not backup.exists(): shutil.copy2(target,backup)
            raise InvalidMetricsFile(f'invalid existing metrics file preserved at {backup}: {exc}') from exc
    data.setdefault('schema_version','1.0'); data.setdefault('seed',42); data.setdefault('generator',{'version':'0.10.0','n_users':50,'n_sender_families':40}); data.setdefault('real_data',{'n_emails':None,'n_owners':None,'preliminary':None}); data.setdefault('experiments',{}); data.setdefault('limitations',[])
    exp=data['experiments'].setdefault(experiment_id,{})
    exp[split_name]=payload
    previous=target.with_name('metrics.json.bak')
    if target.exists() and target.stat().st_size and not previous.exists(): shutil.copy2(target,previous)
    fd,tmp=tempfile.mkstemp(prefix=target.name+'.',suffix='.tmp',dir=target.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f: json.dump(data,f,indent=2,ensure_ascii=False); f.write('\n'); f.flush(); os.fsync(f.fileno())
        with open(tmp,encoding='utf-8') as f: json.load(f)
        os.replace(tmp,target)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise
    return data
