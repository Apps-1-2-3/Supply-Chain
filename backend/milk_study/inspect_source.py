"""Inspect real, documented milk metadata before replacing the existing application."""
from pathlib import Path
import urllib.request
import rdata

ROOT = Path(__file__).resolve().parent
SOURCE = 'https://raw.githubusercontent.com/bradleyboehmke/completejourney/master/data/'

def download(name):
    path = ROOT / name
    if not path.exists():
        print('Downloading', name, flush=True)
        urllib.request.urlretrieve(SOURCE+name, path)
    return path

if __name__ == '__main__':
    products = rdata.read_rda(download('products.rda'))['products']
    print(products.columns.tolist(), flush=True)
    milk = products[products.product_category.str.contains('MILK', case=False, na=False)]
    print(milk.groupby(['product_category','product_type','package_size'],dropna=False).size().to_string(), flush=True)
    milk.to_csv(ROOT/'milk_product_metadata.csv', index=False)
    download('transactions.rds')
