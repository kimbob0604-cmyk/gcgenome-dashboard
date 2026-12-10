# 지씨지놈 대시보드

지씨지놈(340450) 실적·성장 지표·기술·글로벌 비교·미국 허가·시총 애드 정리. 투자 권유 아님. 이미지 출처: 지씨지놈 IR.

- 배포: https://kimbob0604-cmyk.github.io/gcgenome-dashboard/
- 구조: `src/`(본문·스타일) + `data/`(주가·피어) → `python3 build.py` → `docs/index.html`
- 시세: 장중 현재가는 화면이 범스보드 `data/quotes.json` 을 1분마다 읽는다. 일봉·미국 피어 종가는 `update.py` → `docs/data/daily.json` (`.github/workflows/daily.yml`, 하루 2번)
- 피칭·예상 질의의 시총·상승 여력은 현재가로 계산해 채운다 (본문의 `{{sMc}}` 같은 자리표시). 매출·배수·성공확률 가정은 고정. 의견(절반 매수)은 시총 2,070~2,510억 전제이고 벗어나면 화면에 경고
