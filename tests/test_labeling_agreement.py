import csv
import pytest
from pipeline.email_processing.src.labeling_agreement import fleiss_kappa,agreement_report,read_annotation_files,write_agreement_report

def _files(tmp_path, sets=None):
    paths=[]; sets=sets or [[('e1','Food','0'),('e2','Other','0')]]*3
    for i,rows in enumerate(sets):
        p=tmp_path/f'a{i}.csv'; paths.append(p)
        with p.open('w',newline='',encoding='utf8') as f:
            w=csv.writer(f);w.writerow(['email_id','labeller','is_transaction','category','uncertain']);w.writerows([(e,f'A{i+1}','1',c,u) for e,c,u in rows])
    return paths

def test_hand_calculated_kappa_and_identical():
    assert fleiss_kappa([['A','A','B'],['A','B','B'],['A','A','A']])==pytest.approx(0,abs=1e-12)
    assert fleiss_kappa([['A','A','A'],['B','B','B']])==1

def test_missing_rows_uncertain_exclusions_and_category_report(tmp_path):
    paths=_files(tmp_path,[[('e1','Food','0'),('e2','Other','1')],[('e1','Food','0')],[('e1','Food','0'),('e2','Other','0')]])
    report=write_agreement_report(paths,tmp_path/'out.json',source='TEST ONLY synthetic fixture')
    assert report['source'].startswith('TEST ONLY') and report['items']==1 and report['excluded_uncertain'][0]==1
    assert report['incomplete_or_missing_by_annotator'][1]==1 and report['category_exact_agreement']['Food']==1

def test_bad_files_and_annotator_count(tmp_path):
    paths=_files(tmp_path)
    with pytest.raises(ValueError,match='exactly three'):read_annotation_files(paths[:2])
    paths[2].write_text('email_id,labeller,is_transaction,category\ne1,A1,1,INVALID\n')
    with pytest.raises(ValueError,match='invalid category'):read_annotation_files(paths)

def test_unequal_rating_rejected():
    with pytest.raises(ValueError,match='equal ratings'):fleiss_kappa([['A','B'],['A']])

def test_duplicate_ids_and_identity_clash_rejected(tmp_path):
    paths=_files(tmp_path,[[('e1','Food','0'),('e1','Food','0')],[('e1','Food','0')],[('e1','Food','0')]])
    with pytest.raises(ValueError,match='duplicate email_id'):read_annotation_files(paths)
    paths=_files(tmp_path)
    p=paths[2]
    raw=p.read_text().replace('A3','A2')
    p.write_text(raw)
    with pytest.raises(ValueError,match='distinct'):read_annotation_files(paths)
