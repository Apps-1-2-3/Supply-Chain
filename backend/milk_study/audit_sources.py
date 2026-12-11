"""Inspect actual rows before selecting data for expiry-aware pricing."""
import json
from pathlib import Path
import pandas as pd
from huggingface_hub import list_repo_files, hf_hub_download
ROOT=Path(__file__).parent

def audit():
    current=pd.read_csv(ROOT/'milk_single_sku_transactions.csv')
    result={'verified_current_source':{
        'rows':len(current),'product_ids':current.product_id.unique().tolist(),
        'product_types':current.product_type.unique().tolist(),
        'packages':current.package_size.unique().tolist(),
        'positive_price_count':int(current.observed_unit_price_usd.gt(0).sum()),
        'distinct_paid_prices':int(current.observed_unit_price_usd.nunique()),
        'paid_price_usd_per_gallon_quantiles':current.observed_unit_price_usd.quantile([0,.05,.5,.95,1]).to_dict(),
        'missing_for_pricing':['posted prices in nonpurchase periods','complete store demand','batch expiry','inventory','procurement cost'],
        'conclusion':'Verified milk purchases; not a measured expiry-aware demand-response dataset.'}}
    repo='DataFrek/Dairy_Data'
    names=[n for n in list_repo_files(repo,repo_type='dataset') if n.endswith('.csv')]
    if names:
        path=hf_hub_download(repo,names[0],repo_type='dataset')
        frame=pd.read_csv(path)
        milk=frame[frame['Product Name'].astype(str).str.strip().str.casefold().eq('milk')]
        info={'source':'https://huggingface.co/datasets/'+repo,'file':names[0],
              'all_rows':len(frame),'milk_rows':len(milk),'columns':list(frame.columns),
              'provenance':'Retailer collection method and original observational origin not verified; do not use as verified empirical pricing data.'}
        if len(milk):
            date=pd.to_datetime(milk['Date'],errors='coerce')
            expiry=pd.to_datetime(milk['Expiration Date'],errors='coerce')
            info['rows_date_after_expiry']=int((date>expiry).sum())
            info['rows_sold_above_quantity']=int((milk['Quantity Sold (liters/kg)']>milk['Quantity (liters/kg)']).sum())
            milk.head(20).to_csv(ROOT/'candidate_dairy_milk_sample.csv',index=False)
        result['unverified_candidate']=info
    result['decision']='Keep verified milk purchases as context. No replacement verified for observed expiry-dependent sales response. Pricing curves must be explicit user-calibrated scenarios unless suitable retailer/experimental records are obtained.'
    (ROOT/'pricing_data_audit.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))

if __name__=='__main__': audit()
