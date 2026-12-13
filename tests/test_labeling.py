import csv
from pipeline.email_processing.src.labeling import FIELDS, blank_template, validate_annotations, make_shared_subset, create_split

def test_template_and_valid_row(tmp_path):
    p=tmp_path/'a.csv'; blank_template(p,['e1'],'A1')
    with p.open(newline='',encoding='utf-8') as f: rows=list(csv.DictReader(f))
    assert list(rows[0])==FIELDS and rows[0]['email_id']=='e1'
    rows[0].update(is_transaction='1',direction='DEBIT',amount_rupees='12.50',currency='INR',txn_date='2025-01-01',merchant_norm='SHOP',category='Shopping',txn_type='PURCHASE',uncertain='0',multi_txn='0',date_ambiguous='0')
    with p.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
    assert validate_annotations(p)==[]

def test_invalid_and_duplicate(tmp_path):
    p=tmp_path/'a.csv'; blank_template(p,['e1','e1'],'A1')
    errs=validate_annotations(p)
    assert any('duplicate' in e for e in errs)

def test_shared_subset_and_grouped_split_deterministic(tmp_path):
    ids=[f'e{i}' for i in range(60)]
    chosen=make_shared_subset(ids,tmp_path/'shared',50)
    assert len(chosen)==50
    assert all((tmp_path/'shared'/f'{a}_shared.csv').exists() for a in ('A1','A2','A3'))
    src=tmp_path/'emails.csv'; src.write_text('email_id,sender_family_id\n'+''.join(f'e{i},f{i%10}\n' for i in range(60)))
    a=create_split(src,tmp_path/'a.csv',tmp_path/'a.json'); b=create_split(src,tmp_path/'b.csv',tmp_path/'b.json')
    assert a.equals(b)
    assert (tmp_path/'a.csv').read_bytes()==(tmp_path/'b.csv').read_bytes()

def test_split_id_only_frozen_overwrite_protection(tmp_path):
    src=tmp_path/'raw.csv'; src.write_text('email_id,sender_domain,body_text\ne1,a.example,secret\ne2,b.example,secret\n')
    out=tmp_path/'split.csv';create_split(src,out,tmp_path/'meta.json',frozen=True)
    assert out.read_text().splitlines()[0]=='email_id,split' and 'secret' not in out.read_text()
    import pytest
    with pytest.raises(FileExistsError):create_split(src,out,tmp_path/'meta.json',frozen=True)

def test_validator_cross_field_flags_and_pii(tmp_path):
    p=tmp_path/'bad.csv'; blank_template(p,['e1','e2'],'A1')
    row={k:'' for k in FIELDS};row.update(email_id='e1',labeller='A1',is_transaction='1',direction='DEBIT',amount_rupees='-3',currency='ZZZ',txn_date='2025-99-99',merchant_norm='X',category='Food',txn_type='SALARY',uncertain='1',multi_txn='0',date_ambiguous='0',notes='unclear amount; alice@example.com')
    row2={**row,'email_id':'e2','notes':''}
    with p.open('w',newline='',encoding='utf-8') as f:w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows([row,row2])
    errs=validate_annotations(p)
    assert any('currency' in e for e in errs) and any('CREDIT' in e for e in errs) and any('uncertainty reason' in e for e in errs) and any('PII' in e for e in errs)
