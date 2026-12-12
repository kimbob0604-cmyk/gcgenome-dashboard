"""news.py 의 재시도 분류·실패 보고·종료 코드 확인 (네트워크 없이).  python3 -m unittest test_news -v"""
import contextlib, io, json, os, socket, sys, tempfile, unittest, urllib.error
from pathlib import Path
from unittest import mock

import news


def http(code):
    return urllib.error.HTTPError('https://example.invalid/x', code, 'x', {}, None)


class Body:
    def read(self):
        return b'ok'


class Transient(unittest.TestCase):
    def test_retryable(self):
        for e in (http(429), http(500), http(503), TimeoutError('timed out'), ConnectionResetError(),
                  urllib.error.URLError(TimeoutError('timed out')), urllib.error.URLError(ConnectionRefusedError()),
                  urllib.error.URLError(socket.gaierror(socket.EAI_AGAIN, 'try again'))):
            self.assertTrue(news.transient(e), repr(e))

    def test_not_retryable(self):
        for e in (http(400), http(403), http(404), ValueError('DART 목록 형식 변경'), KeyError('datetime'),
                  json.JSONDecodeError('Expecting value', '', 0), urllib.error.URLError('unknown url type'),
                  urllib.error.URLError(socket.gaierror(socket.EAI_NONAME, 'not known'))):
            self.assertFalse(news.transient(e), repr(e))


class Get(unittest.TestCase):
    def run_get(self, effects, **kw):
        with mock.patch('urllib.request.urlopen', side_effect=effects) as op, mock.patch('time.sleep') as sl, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            try:
                out = news.get('https://example.invalid/secret-path', **kw)
            except Exception as e:
                out = e
        return out, op.call_count, [c.args[0] for c in sl.call_args_list], err.getvalue()

    def test_backoff_then_success(self):
        out, calls, waits, err = self.run_get([http(503), http(429), Body()])
        self.assertEqual((out, calls, waits), (b'ok', 3, [2, 4]))
        self.assertIn('example.invalid', err)
        self.assertNotIn('secret-path', err)          # 주소 경로(토큰)는 기록하지 않는다

    def test_gives_up_after_tries(self):
        out, calls, waits, _ = self.run_get([http(503)] * 5, tries=4)
        self.assertIsInstance(out, urllib.error.HTTPError)
        self.assertEqual((calls, waits), (4, [2, 4, 8]))

    def test_no_retry_on_4xx(self):
        out, calls, waits, _ = self.run_get([http(404), Body()])
        self.assertIsInstance(out, urllib.error.HTTPError)
        self.assertEqual((calls, waits), (1, []))

    def test_single_try(self):
        out, calls, waits, _ = self.run_get([http(503), Body()], tries=1)
        self.assertEqual((calls, waits), (1, []))


class Main(unittest.TestCase):
    def run_main(self, failing):
        """failing: {출처: 예외}. (종료 코드, 표준출력, 실행 요약, news.json 이 쓰였는지) 를 돌려준다"""
        def src(name, value):
            def f(*a):
                if name in failing:
                    raise failing[name]
                return value
            return f
        with tempfile.TemporaryDirectory() as d:
            out, summary = Path(d) / 'news.json', Path(d) / 'summary.md'
            with mock.patch.object(news, 'OUT', out), mock.patch.object(news, 'ALERT', Path(d) / 'alert.json'), \
                    mock.patch.object(news, 'naver_news', src('네이버 뉴스', [])), \
                    mock.patch.object(news, 'google_news', src('구글 뉴스', [])), \
                    mock.patch.object(news, 'reports', src('리포트', [])), mock.patch.object(news, 'dart', src('DART', [])), \
                    mock.patch.object(sys, 'argv', ['news.py']), \
                    mock.patch.dict(os.environ, {'GITHUB_ACTIONS': 'true', 'GITHUB_STEP_SUMMARY': str(summary)}), \
                    contextlib.redirect_stdout(io.StringIO()) as so, contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as cm:
                news.main()
            return cm.exception.code, so.getvalue(), summary.read_text() if summary.exists() else '', out.exists()

    def test_all_ok(self):
        code, so, summary, wrote = self.run_main({})
        self.assertEqual((code, summary, wrote), (0, '', True))
        self.assertNotIn('::', so)

    def test_partial_failure_still_fails(self):
        code, so, summary, wrote = self.run_main({'네이버 뉴스': http(503), '리포트': KeyError('researchContent')})
        self.assertEqual((code, wrote), (2, True))
        self.assertIn('::error title=news 네이버 뉴스 실패::네이버 뉴스: HTTPError: HTTP Error 503', so)
        self.assertIn("::error title=news 리포트 실패::리포트: KeyError: 'researchContent'", so)
        self.assertNotIn('::warning', so)
        self.assertIn('출처 2/4 실패', summary)
        self.assertIn('exit 2', summary)
        self.assertIn('| 네이버 뉴스 | 실패 | HTTPError: HTTP Error 503: x |', summary)
        self.assertIn('| 구글 뉴스 | 성공 |  |', summary)

    def test_dart_with_others(self):
        code, so, summary, _ = self.run_main({'구글 뉴스': TimeoutError('timed out'), 'DART': http(500)})
        self.assertEqual(code, 2)
        self.assertIn('::error title=news 구글 뉴스 실패::', so)
        self.assertIn('::warning title=news DART 실패::', so)

    def test_dart_alone_is_warning(self):
        code, so, summary, wrote = self.run_main({'DART': ValueError('DART 목록 형식 변경')})
        self.assertEqual((code, wrote), (0, True))
        self.assertIn('::warning title=news DART 실패::DART: ValueError: DART 목록 형식 변경', so)
        self.assertNotIn('::error', so)
        self.assertIn('exit 0', summary)

    def test_all_failed(self):
        code, so, summary, wrote = self.run_main({n: http(502) for n in news.SOURCES})
        self.assertEqual((code, wrote), (1, False))
        self.assertEqual(so.count('::error title=news '), 4)
        self.assertIn('출처 4/4 실패', summary)
        self.assertIn('exit 1', summary)

    def test_message_escaping(self):
        code, so, summary, _ = self.run_main({'구글 뉴스': ValueError('100% a|b\nnext')})
        self.assertIn('::error title=news 구글 뉴스 실패::구글 뉴스: ValueError: 100%25 a|b next', so)
        self.assertIn('100% a\\|b next', summary)


if __name__ == '__main__':
    unittest.main()
