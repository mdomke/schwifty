#!/usr/bin/env python

import io

import httpx2
import pandas

from scripts.output import write_json
from scripts.remap import convert_to_v2
from scripts.retired import load_previous
from scripts.retired import merge


# bits.no answers 403 to the default Python user agent.
URL = "https://www.bits.no/document/iban/"
HEADERS = {"User-Agent": "schwifty registry updater (https://github.com/mdomke/schwifty)"}
OUTPUT = "schwifty/bank_registry/generated_no.v2.json"
MIN_RECORDS = 1000


def fetch():
    response = httpx2.get(URL, headers=HEADERS, follow_redirects=True, timeout=60)
    response.raise_for_status()
    return response.content


def process(content):
    datas = pandas.read_excel(io.BytesIO(content), sheet_name=0, dtype=str, header=None)
    datas.fillna("", inplace=True)

    registry = [
        {
            "country_code": "NO",
            "primary": True,
            "bic": str(bic).upper().strip(),
            "bank_code": bank_code,
            "name": name,
            "short_name": name,
        }
        for bank_code, bic, name in list(datas.itertuples(index=False))[1:]
        if bank_code != ""
    ]
    if len(registry) < MIN_RECORDS:
        raise ValueError(f"Only {len(registry)} records parsed, the layout may have changed")
    return registry


if __name__ == "__main__":
    # The table of Bits only contains current bank codes, so the previous registry is the only
    # source for codes that have been removed since. Read it before replacing it.
    data = merge(process(fetch()), load_previous(OUTPUT))
    write_json(OUTPUT, convert_to_v2(data), indent=2)
