"""지씨지놈 키워드로 뉴스·증권사 리포트·DART 공시를 모아 docs/data/news.json 에 쌓는다.

- 뉴스: 네이버 종목 뉴스(m.stock.naver.com) + 구글 뉴스 RSS('지씨지놈' OR 'GC지놈' OR PancSight)
- 리포트: 네이버 리서치 기업 리포트 최근 목록에서 종목코드 340450 만 골라 상세(의견·목표가·요약·PDF)까지
- 공시: DART 공시 검색(회사명)
받기에 실패한 출처는 직전 값을 그대로 둔다. 쌓인 기록은 지우지 않고 뉴스만 180일·400건으로 자른다.
재시도는 일시 오류(타임아웃·연결 끊김·429·5xx)에만 2·4초로 늘려 가며 한다. 실패한 출처와 사유는 Actions 어노테이션·실행 요약에 남긴다.
종료 코드: 0 정상(DART 만 실패 포함) · 1 전부 실패 · 2 일부 실패.

  python3 news.py            # 평소 (리포트는 최근 3쪽 = 약 300건만 훑음)
  python3 news.py --pages 30 # 리포트 백필
  python3 news.py --send     # 직전 실행이 alert.json 에 남긴 새 소식을 텔레그램으로 (Actions 가 푸시 뒤 부름)

텔레그램: 환경변수 STOCK_TG_TOKEN·STOCK_TG_CHAT(@beomjun_stock_bot). 없으면 보내지 않는다.
새 소식 = 이번 실행에서 처음 본 것 중 최근 2일 안 날짜(구글이 옛 기사를 다시 띄우는 것 거름). 첫 실행·백필 때는 보내지 않는다.
"""
import argparse, html, http.client, json, os, re, socket, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

OUT = Path(__file__).parent / 'docs/data/news.json'
ALERT = Path(__file__).parent / 'alert.json'      # 커밋하지 않음 (.gitignore)
SITE = 'https://kimbob0604-cmyk.github.io/gcgenome-dashboard/'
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


SOURCES = ('네이버 뉴스', '구글 뉴스', '리포트', 'DART')
BACKOFF = 2   # 재시도 대기(초): 2, 4, 8 ... 로 늘린다


def transient(e):
    """다시 받아 볼 만한 일시 오류인가: 타임아웃·연결 끊김·429·5xx. 그 밖의 4xx 나 형식 오류는 다시 해도 같으니 바로 실패"""
    if isinstance(e, urllib.error.HTTPError):
        return e.code == 429 or 500 <= e.code < 600
    if isinstance(e, urllib.error.URLError):
        e = e.reason
    if isinstance(e, socket.gaierror):
        return e.errno == socket.EAI_AGAIN
    return isinstance(e, (TimeoutError, socket.timeout, ConnectionError, http.client.IncompleteRead))


def why(e):
    """실패 사유 한 줄"""
    return re.sub(r'\s+', ' ', f'{type(e).__name__}: {e}').strip()[:300]


def get(url, data=None, ref=None, tries=3, timeout=20):
    h = {'User-Agent': 'Mozilla/5.0'}
    if ref:
        h['Referer'] = ref
    for i in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout).read()
        except Exception as e:
            if i == tries - 1 or not transient(e):
                raise
            wait = BACKOFF * 2 ** i
            # 주소에는 텔레그램 토큰이 들어갈 수 있어 호스트만 적는다
            print(f'{urllib.parse.urlsplit(url).netloc} 일시 오류({why(e)}) - {wait}초 뒤 재시도 {i + 1}/{tries - 1}', file=sys.stderr)
            time.sleep(wait)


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
    x = get('https://dart.fss.or.kr/dsab007/detailSearch.ax', d, 'https://dart.fss.or.kr/dsab007/main.do', tries=3, timeout=40).decode()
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


def esc(t):
    return html.escape(str(t or ''), quote=False)


def message(items):
    """한 통으로 묶는다. 리포트·공시는 다, 뉴스는 5건까지"""
    head = f'<b>지씨지놈 새 소식 {len(items)}건</b>'
    try:
        q = json.loads(get('https://kimbob0604-cmyk.github.io/beoms-dashboard/data/quotes.json'))[CODE]
        mc = q[0] * 2365.08 / 1e4
        head += f' · {q[0]:,.0f}원 ({q[1]:+.2f}%) · 시총 {mc:,.0f}억 · Base 4,379억 대비 {(4379 / mc - 1) * 100:+.0f}%'
    except Exception:
        pass
    lines, kinds = [head], {'rep': '리포트', 'dart': '공시', 'news': '뉴스'}
    for kind in ('rep', 'dart', 'news'):
        xs = [x for k, x in items if k == kind]
        for x in xs[:5 if kind == 'news' else 20]:
            tag = ''.join(f' #{t}' for t in x.get('tag', []))
            who = x.get('b') if kind == 'rep' else ('DART' if kind == 'dart' else x.get('src'))
            extra = ''
            if kind == 'rep':
                op = x.get('op') if x.get('op') not in ('', '없음', None) else 'NR'
                extra = f" · {op}{' · 목표가 %s원' % format(int(x['goal']), ',') if x.get('goal') else ''}"
                if x.get('h'):
                    extra += '\n  ' + esc(' / '.join(x['h'][:2]))
            title = f'<a href="{esc(x["u"])}">{esc(x["t"])}</a>' if x.get('u') else esc(x['t'])
            lines.append(f"\n[{kinds[kind]}] <b>{esc(who)}</b> {x['d'][5:10].replace('-', '/')}{tag}\n{title}{extra}")
        if kind == 'news' and len(xs) > 5:
            lines.append(f'\n뉴스 외 {len(xs) - 5}건')
    lines.append(f'\n<a href="{SITE}#news">뉴스·리포트 탭</a> · <a href="{SITE}#mom">모멘텀</a>')
    return '\n'.join(lines)


def send(test=False):
    tok, chat = os.environ.get('STOCK_TG_TOKEN'), os.environ.get('STOCK_TG_CHAT')
    if test:   # 수동 실행에서 연결 확인용: 최신 리포트·뉴스 한 건씩
        j = json.loads(OUT.read_text())
        ALERT.write_text(json.dumps([('rep', j['rep'][0]), ('news', j['news'][0])], ensure_ascii=False))
    if not ALERT.exists():
        return
    items = json.loads(ALERT.read_text())
    if not items:
        return
    if not (tok and chat):
        print('텔레그램 비밀값 없음 - 보내지 않음', file=sys.stderr)
        return
    body = urllib.parse.urlencode({'chat_id': chat, 'text': ('[테스트] ' if test else '') + message(items)[:4000], 'parse_mode': 'HTML',
                                   'disable_web_page_preview': 'true'}).encode()
    r = json.loads(get(f'https://api.telegram.org/bot{tok}/sendMessage', body, tries=1))
    if not r.get('ok'):
        raise SystemExit(f'텔레그램 실패: {r}')
    ALERT.unlink()
    print(f'텔레그램 {len(items)}건 보냄')


def report(fail):
    """실패한 출처와 사유를 Actions 어노테이션·실행 요약에 남긴다. 종료 코드는 건드리지 않는다"""
    if not fail:
        return
    every = len(fail) == len(SOURCES)
    hard = [n for n in fail if n != 'DART']
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        for name, reason in fail.items():
            # 혼자 실패해도 실행을 실패로 만들지 않는 DART 만 경고, 나머지는 오류
            level = 'error' if every or name != 'DART' else 'warning'
            msg = f'{name}: {reason}'.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
            print(f'::{level} title=news {name} 실패::{msg}', flush=True)
    path = os.environ.get('GITHUB_STEP_SUMMARY')
    if not path:
        return
    end = ('전부 실패 → exit 1 (news.json 그대로)' if every else
           '일부 실패 → exit 2 (실행 실패)' if hard else 'DART 만 실패 → exit 0 (경고)')
    rows = [f"| {n} | {'실패' if n in fail else '성공'} | {fail.get(n, '').replace('|', chr(92) + '|')} |" for n in SOURCES]
    try:
        with open(path, 'a', encoding='utf-8') as f:
            f.write('\n'.join([f'### news 받기: 출처 {len(fail)}/{len(SOURCES)} 실패', '', end, '',
                                '| 출처 | 결과 | 사유 |', '|---|---|---|', *rows, '']) + '\n')
    except OSError as e:
        print(f'실행 요약 쓰기 실패: {e}', file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pages', type=int, default=3)
    ap.add_argument('--send', action='store_true')
    ap.add_argument('--test', action='store_true', help='--send 와 함께: 최신 리포트·뉴스로 시험 발송')
    a = ap.parse_args()
    if a.send:
        return send(a.test)
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    new = {'news': list(old.get('news', [])), 'rep': list(old.get('rep', [])), 'dart': list(old.get('dart', []))}
    fail = {}   # 출처 → 실패 사유

    got = []
    for name, fn in (('네이버 뉴스', naver_news), ('구글 뉴스', google_news)):
        try:
            got += fn()
        except Exception as e:
            fail[name] = why(e)
            print(f'{name} 실패: {fail[name]}', file=sys.stderr)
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
        fail['리포트'] = why(e)
        print(f"리포트 실패: {fail['리포트']}", file=sys.stderr)
    try:
        ids = {x['id'] for x in new['dart']}
        new['dart'] = sorted(new['dart'] + [x for x in dart() if x['id'] not in ids], key=lambda x: x['id'], reverse=True)
    except Exception as e:
        fail['DART'] = why(e)
        print(f"DART 실패: {fail['DART']}", file=sys.stderr)

    # 새 소식: 직전 파일에 없던 것 중 최근 2일 (첫 실행·백필이면 보내지 않음)
    since = (datetime.now(KST) - timedelta(days=2)).strftime('%Y-%m-%d')
    seen_old = {'news': {norm(x['t']) for x in old.get('news', [])}, 'rep': {x['id'] for x in old.get('rep', [])},
                'dart': {x['id'] for x in old.get('dart', [])}}
    fresh = [] if not old or a.pages > 3 else [
        (k, x) for k in ('rep', 'dart', 'news') for x in new[k]
        if (norm(x['t']) if k == 'news' else x['id']) not in seen_old[k] and x['d'][:10] >= since]
    for kind in ('news', 'rep', 'dart'):
        for x in new[kind]:
            x['tag'] = tags(x['t'], x.get('s', ''), ' '.join(x.get('h', [])))
    report(fail)
    if fail and len(fail) == 4:
        sys.exit(1)
    if new != {k: old.get(k) for k in ('news', 'rep', 'dart')}:
        new['built'] = datetime.now(KST).isoformat(timespec='minutes')
        OUT.write_text(json.dumps(new, ensure_ascii=False, separators=(',', ':')))
        if fresh:
            prev = json.loads(ALERT.read_text()) if ALERT.exists() else []   # 못 보낸 것이 남아 있으면 합침
            ALERT.write_text(json.dumps(prev + fresh, ensure_ascii=False))
            print(f'새 소식 {len(fresh)}건 → alert.json')
        print(f"docs/data/news.json 갱신: 뉴스 {len(new['news'])} · 리포트 {len(new['rep'])} · 공시 {len(new['dart'])}")
    # DART 는 해외(GitHub) 접속이 자주 느려 혼자 실패하면 경고만 (다음 시간에 다시 받음)
    sys.exit(2 if [f for f in fail if f != 'DART'] else 0)


if __name__ == '__main__':
    main()
