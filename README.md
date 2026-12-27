# 지씨지놈 대시보드

> 2026-12-27 화면을 https://kimbob0604-cmyk.github.io/stock-research/gcgenome/ 로 옮겼다. 이 주소는 새 주소로 넘어간다. `docs/data/` 의 뉴스와 일봉은 여기서 계속 모으고 새 화면이 읽으므로 이 저장소를 지우거나 비공개로 바꾸지 않는다.

지씨지놈(340450) 실적·성장 지표·기술·글로벌 비교·미국 허가·시총 애드 정리. 투자 권유 아님. 이미지 출처: 지씨지놈 IR.

- 배포: https://kimbob0604-cmyk.github.io/gcgenome-dashboard/
- 구조: `src/`(본문·스타일) + `data/`(주가·피어) → `python3 build.py` → `docs/index.html`
- 시세: 장중 현재가는 화면이 범스보드 `data/quotes.json` 을 1분마다 읽는다. 일봉·미국 피어 종가는 `update.py` → `docs/data/daily.json` (`.github/workflows/daily.yml`, 하루 2번)
- 화면의 시총·목표 시총 대비 %는 현재가로 계산해 채운다 (본문의 `{{pBase}}` 같은 자리표시). 판단(Sell·Hold·Buy)과 목표 시총(Bear 1,412억·미국만 Bear 2,379억·Base 4,379억·Bull 7,189억)은 내 메모(12/1 NH 콥데이) 기준 고정. 시총이 Bear 아래나 Base 위로 가면 화면 맨 위에 알림이 뜬다.
- 뉴스·리포트·공시: `news.py` → `docs/data/news.json` (`.github/workflows/news.yml`, 한국 08~20시 매시). 키워드 지씨지놈·GC지놈·PancSight, 출처 네이버 종목 뉴스·구글 뉴스·네이버 리서치(종목코드로 거름)·DART. 네이버에 없는 리포트는 `news.py` 의 MANUAL 에 손으로 추가. 리포트 백필은 `python3 news.py --pages 80`
- 모멘텀 탭: `src/body.part` 의 `MOM` 배열(시점·기한·통과/어긋남 판단·뉴스 매칭 키워드). 기한이 지나면 "지연?"으로 바뀐다
- 텔레그램: news.yml 이 푸시 뒤 `news.py --send` 로 새 소식(처음 본 것 중 최근 2일)을 @beomjun_stock_bot 으로 한 통에 묶어 보낸다. 저장소 비밀값 STOCK_TG_TOKEN·STOCK_TG_CHAT 필요(없으면 안 보냄)
