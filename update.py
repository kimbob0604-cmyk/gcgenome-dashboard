"""일봉(국내 5종목, 네이버)·미국 피어 종가(Yahoo)를 받아 docs/data/daily.json 을 다시 쓴다.
장중 현재가는 화면이 범스보드 quotes.json 에서 직접 읽는다. 받기에 실패한 종목은 직전 값을 그대로 둔다."""
import json, re, sys, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).parent / 'docs/data/daily.json'
KR = ['340450', '394800', '251970', '228760', '461030']   # 지씨지놈, 쓰리빌리언, 펌텍코리아, 지노믹트리, 아이엠비디엑스
US = ['GRAL', 'GH', 'NTRA']


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=20).read()


def kr_daily(code):
    xml = get(f'https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count=600&requestType=0')
    rows = re.findall(rb'data="(\d{8})\|[^|]*\|[^|]*\|[^|]*\|(\d+)\|', xml)
    rows = [(f'{d[:4].decode()}-{d[4:6].decode()}-{d[6:].decode()}', int(c)) for d, c in rows if int(c) > 0]
    if len(rows) < 20:
        raise ValueError(f'일봉 {len(rows)}개')
    return {'d': [r[0] for r in rows], 'c': [r[1] for r in rows]}


def us_daily(tk):
    j = json.loads(get(f'https://query1.finance.yahoo.com/v8/finance/chart/{tk}?range=1y&interval=1d'))
    r = j['chart']['result'][0]
    rows = [(t, c) for t, c in zip(r['timestamp'], r['indicators']['quote'][0]['close']) if c]
    day = datetime.fromtimestamp(rows[-1][0], timezone(timedelta(hours=-5))).strftime('%Y-%m-%d')
    return {'d': day, 'px': round(rows[-1][1], 2), 'y1': round(rows[-1][1] / rows[0][1] - 1, 4)}


def main():
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    new = {'kr': dict(old.get('kr', {})), 'us': dict(old.get('us', {}))}
    fail = []
    for key, codes, fn in (('kr', KR, kr_daily), ('us', US, us_daily)):
        for c in codes:
            try:
                new[key][c] = fn(c)
            except Exception as e:
                fail.append(c)
                print(f'{c} 실패: {e}', file=sys.stderr)
    if len(fail) == len(KR) + len(US):
        sys.exit(1)
    if new != {k: old.get(k) for k in ('kr', 'us')}:
        new['built'] = datetime.now(timezone(timedelta(hours=9))).isoformat(timespec='minutes')
        OUT.write_text(json.dumps(new, separators=(',', ':')))
        print('docs/data/daily.json 갱신')
    # 일부라도 실패하면 알 수 있게 실행을 실패로 남긴다 (받은 것은 위에서 이미 저장)
    sys.exit(2 if fail else 0)


main()
