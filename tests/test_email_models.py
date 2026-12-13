from pipeline.email_processing.src.extract.fields import extract_fields, normalise_merchant, _snippet
from pipeline.email_processing.src.labeling_agreement import fleiss_kappa, agreement_report
from pipeline.email_processing.src.models.classify import classify_email

def test_extraction_currency_formats_dates_and_reference():
    for index, amount in enumerate(('Rs. 1,250.50','INR 1,250.50','₹ 1,250.50')):
        got=extract_fields({'message_id':f'currency-{index}','subject':'Payment successful','body_text':f'{amount} debited at Sample Mart on 15-02-2025 UTR: ABC1234567'})
        assert got['amount_paise']==125050 and got['txn_date']=='2025-02-15' and got['direction']=='DEBIT' and got['reference_id']=='ABC1234567'
    assert extract_fields({'message_id':'salary-1','subject':'salary','body_text':'INR 1.5 lakh credited by Sample Corp on 2025-02-15'})['amount_paise']==15000000

def test_extraction_negative_and_merchant_normalization():
    assert extract_fields({'subject':'Bill due reminder','body_text':'Rs 500 due'}) is None
    assert normalise_merchant('Sample Store Pvt Ltd')=='SAMPLE STORE'

def test_extraction_subscription_transfer_and_sender_merchant():
    subscription=extract_fields({'message_id':'subscription-1','subject':'Foodie renewal','body_text':'Your subscription was renewed on 2 Jan 2025. Amount charged: Rs 199.00.','sender_domain':'mail.foodie.example'})
    assert subscription['amount_paise']==19900 and subscription['txn_date']=='2025-01-02' and subscription['merchant_norm']=='FOODIE'
    transfer=extract_fields({'message_id':'transfer-1','subject':'Account transfer completed','body_text':'Your account transfer of ₹10,990 was completed on 02-Jan-25. This is not a purchase.'})
    assert transfer['direction']=='DEBIT'

def test_extracted_snippet_matches_contract_optional_text_field():
    got=extract_fields({'message_id':'snippet-1','subject':'  Payment successful  ',
                        'body_text':' Amount Rs 125 debited   on 15-02-2025 '})
    assert got['snippet']=='Payment successful Amount Rs 125 debited on 15-02-2025'
    assert isinstance(got['snippet'],str)
    assert extract_fields({'message_id':'snippet-2','subject':'Payment successful', 'body_text':'Rs 125 debited on 15-02-2025'})['snippet']

def test_extracted_snippet_handles_null_and_empty_subject_body():
    body_only=extract_fields({'message_id':'body-only','subject':None,
                              'body_text':'Rs 125 debited on 15-02-2025'})
    assert body_only['snippet']=='Rs 125 debited on 15-02-2025'
    assert 'None' not in body_only['snippet']

    subject_only=extract_fields({'message_id':'subject-only','subject':'Payment Rs 125 debited on 15-02-2025',
                                 'body_text':None})
    assert subject_only['snippet']=='Payment Rs 125 debited on 15-02-2025'

    empty=extract_fields({'subject':'  ', 'body_text':None})
    assert empty is None
    assert _snippet({'subject':None, 'body_text':'  '}) is None

def test_extracted_snippet_uses_only_subject_and_body_fields():
    email={'subject':'Payment Rs 125 debited on 15-02-2025',
           'body_text':'', 'sender_domain':'should-not-appear.example',
           'message_id':'synthetic-id'}
    got=extract_fields(email)
    assert got['snippet']=='Payment Rs 125 debited on 15-02-2025'
    assert 'should-not-appear' not in got['snippet']
    assert 'synthetic-id' not in got['snippet']

def test_fleiss_and_missing_ratings():
    assert fleiss_kappa([['A','A','A'],['B','B','B']])==1
    report=agreement_report([[{'email_id':'1','category':'Food'}],[{'email_id':'1','category':'Food'}]])
    assert report['exact_agreement']==1 and report['items']==1
