"""지씨지놈 키워드로 뉴스·증권사 리포트·DART 공시를 모아 docs/data/news.json 에 쌓는다.

- 뉴스: 네이버 종목 뉴스(m.stock.naver.com) + 구글 뉴스 RSS('지씨지놈' OR 'GC지놈' OR PancSight)
- 리포트: 네이버 리서치 기업 리포트 최근 목록에서 종목코드 340450 만 골라 상세(의견·목표가·요약·PDF)까지
- 공시: DART 공시 검색(회사명)
받기에 실패한 출처는 직전 값을 그대로 둔다. 쌓인 기록은 지우지 않고 뉴스만 180일·400건으로 자른다.

  python3 news.py            # 평소 (리포트는 최근 3쪽 = 약 300건만 훑음)
  python3 news.py --pages 30 # 리포트 백필
"""
import argparse, html, json, re, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

OUT = Path(__file__).parent / 'docs/data/news.json'
CODE, NAME = '340450', '지씨지놈'
KEYS = ['지씨지놈', 'GC지놈', 'GC Genome', 'PancSight', '판크사이트']
KST = timezone(timedelta(hours=9))
# 모멘텀 탭과 맞춘 꼬리표: 제목·요약에 이 말이 있으면 붙인다
TAGS = {
    'FDA': ['FDA', 'PancSight', '판크사이트', '췌장', '혁신의료기기', 'BDD'],
    '가던트': ['가던트', 'Guardant', '랩텍', 'Lab Tech', 'LabTech', '미국'],
    '일본': ['일본', '후생', 'G-NIPT', 'Lymphotec', '림포텍'],
    '실적': ['실적', '매출', '영업이익', '흑자', '분기', '가이던스', '반기보고서', '분기보고서', '사업보고서', '손익구조'],
    '아이캔서치': ['아이캔서치', 'ai-CANCERCH', '다중암', '캔서치'],
    '주주': ['배당', '주주', '대량보유', '소유상황', '오버행', '보호예수'],
}


def get(url, data=None, ref=None):
    h = {'User-Agent': 'Mozilla/5.0'}
    if ref:
        h['Referer'] = ref
    return urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=20).read()


def clean(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', s or ''))).strip()


def tags(*texts):
    t = ' '.join(texts)
    return [k for k, ws in TAGS.items() if any(w.lower() in t.lower() for w in ws)]


def norm(title):
    """언론사마다 조금씩 다른 제목을 묶으려고 한글·영숫자만 남긴 앞 18자"""
    return re.sub(r'[^0-9A-Za-z가-힣]', '', title)[:18]


def naver_news():
    j = json.loads(get(f'https://m.stock.naver.com/api/news/stock/{CODE}?pageSize=30&page=1'))
    out = []
    for cl in j:
        for it in cl.get('items', []):
            dt = it['datetime']
            out.append({'t': clean(it.get('titleFull') or it['title']), 'src': it.get('officeName', ''),
                        'd': f'{dt[:4]}-{dt[4:6]}-{dt[6:8]} {dt[8:10]}:{dt[10:12]}',
                        'u': it.get('mobileNewsUrl') or f"https://n.news.naver.com/mnews/article/{it['officeId']}/{it['articleId']}",
                        's': clean(it.get('body'))[:160]})
    return out


def google_news():
    q = urllib.parse.quote(' OR '.join(f'"{k}"' for k in KEYS))
    x = get(f'https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko').decode()
    out = []
    for it in re.findall(r'<item>(.*?)</item>', x, re.S):
        g = lambda tag: (re.search(rf'<{tag}[^>]*>(.*?)</{tag}>', it, re.S) or [None, ''])[1]
        title, src = clean(g('title')), clean(g('source'))
        if src and title.endswith(' - ' + src):
            title = title[: -len(src) - 3]
        if not any(k.lower() in (title + clean(g('description'))).lower() for k in KEYS):
            continue
        d = parsedate_to_datetime(g('pubDate')).astimezone(KST).strftime('%Y-%m-%d %H:%M')
        out.append({'t': title, 'src': src, 'd': d, 'u': clean(g('link')), 's': ''})
    return out


def reports(pages, known):
    out = []
    for p in range(1, pages + 1):
        rows = json.loads(get(f'https://m.stock.naver.com/api/research/company?page={p}&pageSize=100'))
        for r in rows:
            if r.get('itemCode') != CODE or int(r['researchId']) in known:
                continue
            rc = json.loads(get(f"https://m.stock.naver.com/api/research/company/{r['researchId']}"))['researchContent']
            heads = [clean(h) for h in re.findall(r'<strong>(.*?)</strong>', rc.get('content') or '', re.S)]
            body = clean(re.sub(r'<strong>.*?</strong>', ' ', rc.get('content') or '', flags=re.S))
            goal = float(rc.get('goalPrice') or 0)
            out.append({'id': int(rc['researchId']), 'd': rc['writeDate'][:10].replace('.', '-'), 'b': rc.get('brokerName', ''),
                        't': clean(rc.get('title')), 'op': (rc.get('opinion') or '').strip(), 'goal': goal or None,
                        'h': [h for h in heads if h][:4], 's': body[:300], 'pdf': rc.get('attachUrl') or '',
                        'u': f"https://m.stock.naver.com/research/company/{rc['researchId']}"})
        if rows and rows[-1]['writeDate'][:10].replace('.', '-') < (datetime.now(KST) - timedelta(days=200)).strftime('%Y-%m-%d'):
            break
    return out


# 네이버 리서치에 올라오지 않은 리포트 (손으로 추가)
MANUAL = [{'id': -1, 'd': '2026-11-02', 'b': '삼성증권', 't': '내실을 다지면서 미국 진출 순항 중', 'op': 'Not Rated', 'goal': None,
           'h': [], 's': '네이버 리서치 미등록. 3Q26 실적과 미국 진출 진행 상황 정리(LTM P/S 7배 언급).', 'pdf': '', 'u': ''}]


def dart():
    end = datetime.now(KST)
    d = urllib.parse.urlencode({'textCrpNm': NAME, 'startDate': (end - timedelta(days=550)).strftime('%Y%m%d'),
                                'endDate': end.strftime('%Y%m%d'), 'maxResults': '100', 'currentPage': '1'}).encode()
    x = get('https://dart.fss.or.kr/dsab007/detailSearch.ax', d, 'https://dart.fss.or.kr/dsab007/main.do').decode()
    out = []
    for r in re.findall(r'<tr>(.*?)</tr>', x, re.S):
        m = re.search(r'rcpNo=(\d+)"[^>]*>(.*?)</a>', r, re.S)
        tds = re.findall(r'<td[^>]*>(.*?)</td>', r, re.S)
        if not m or len(tds) < 5:
            continue
        out.append({'id': m[1], 't': clean(m[2]), 'by': clean(tds[3]), 'd': clean(tds[4]).replace('.', '-'),
                    'u': f'https://dart.fss.or.kr/dsaf001/main.do?rcpNo={m[1]}'})
    if not out and '조회 결과가 없습니다' not in x:
        raise ValueError('DART 목록 형식 변경')
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pages', type=int, default=3)
    a = ap.parse_args()
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    new = {'news': list(old.get('news', [])), 'rep': list(old.get('rep', [])), 'dart': list(old.get('dart', []))}
    fail = []

    got = []
    for name, fn in (('네이버 뉴스', naver_news), ('구글 뉴스', google_news)):
        try:
            got += fn()
        except Exception as e:
            fail.append(name)
            print(f'{name} 실패: {e}', file=sys.stderr)
    seen = {norm(n['t']) for n in new['news']}
    for n in sorted(got, key=lambda n: (n['s'] == '', n['d'])):   # 요약 있는 네이버 기사를 먼저
        if norm(n['t']) not in seen:
            seen.add(norm(n['t']))
            new['news'].append(n)
    cut = (datetime.now(KST) - timedelta(days=180)).strftime('%Y-%m-%d')
    new['news'] = sorted([n for n in new['news'] if n['d'] >= cut], key=lambda n: n['d'], reverse=True)[:400]

    try:
        new['rep'] = [r for r in new['rep'] if r['id'] > 0]
        new['rep'] = sorted(new['rep'] + MANUAL + reports(a.pages, {r['id'] for r in new['rep']}), key=lambda r: (r['d'], r['id']), reverse=True)
    except Exception as e:
        fail.append('리포트')
        print(f'리포트 실패: {e}', file=sys.stderr)
    try:
        ids = {x['id'] for x in new['dart']}
        new['dart'] = sorted(new['dart'] + [x for x in dart() if x['id'] not in ids], key=lambda x: x['id'], reverse=True)
    except Exception as e:
        fail.append('DART')
        print(f'DART 실패: {e}', file=sys.stderr)

    for kind in ('news', 'rep', 'dart'):
        for x in new[kind]:
            x['tag'] = tags(x['t'], x.get('s', ''), ' '.join(x.get('h', [])))
    if fail and len(fail) == 4:
        sys.exit(1)
    if new != {k: old.get(k) for k in ('news', 'rep', 'dart')}:
        new['built'] = datetime.now(KST).isoformat(timespec='minutes')
        OUT.write_text(json.dumps(new, ensure_ascii=False, separators=(',', ':')))
        print(f"docs/data/news.json 갱신: 뉴스 {len(new['news'])} · 리포트 {len(new['rep'])} · 공시 {len(new['dart'])}")
    sys.exit(2 if fail else 0)


main()
