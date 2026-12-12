import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
import app as appmod


@pytest.fixture
def client():
    return appmod.app.test_client()


GOOD = {"quote": "한 줄\n두 줄", "song_title": "곡", "song_artist": "가수", "song_reason": "이유"}


def test_bad_bodies_are_400(client):
    assert client.post('/generate', data='x', content_type='text/plain').status_code == 400
    assert client.post('/generate', json=['a']).status_code == 400
    assert client.post('/generate', json={'theme': 5}).status_code == 400
    assert client.post('/generate', json={'theme': 'ㄱ' * 101}).status_code == 400


def test_missing_ai_fields_give_friendly_502(client, monkeypatch):
    monkeypatch.setattr(appmod, 'generate_quote_and_song', lambda t: {"quote": "x"})
    r = client.post('/generate', json={'theme': '비'})
    assert r.status_code == 502 and 'error' in r.get_json()


def test_error_text_does_not_leak(client, monkeypatch):
    def boom(t):
        raise RuntimeError('https://api.example/v1?key=SECRET_VALUE failed')
    monkeypatch.setattr(appmod, 'generate_quote_and_song', boom)
    r = client.post('/generate', json={'theme': '비'})
    assert r.status_code == 502 and 'SECRET_VALUE' not in r.get_data(as_text=True)


def test_good_response_returns_two_images(client, monkeypatch):
    monkeypatch.setattr(appmod, 'generate_quote_and_song', lambda t: dict(GOOD))
    r = client.post('/generate', json={'theme': '비'})
    d = r.get_json()
    assert r.status_code == 200 and d['hand_b64'] and d['goth_b64'] and d['quote'] == GOOD['quote']


def _lowest_text_row(b64):
    import base64, io
    from PIL import Image
    im = Image.open(io.BytesIO(base64.b64decode(b64))).convert('L')
    px = im.load(); w, h = im.size
    return max((y for y in range(h) for x in range(0, w, 3) if px[x, y] > 60), default=0), h


def test_long_quote_stays_inside_image():
    long_q = "\n".join(["오늘도 천천히 걸어가는 당신의 하루를 응원합니다 정말로 그렇게 생각해요"] * 8)
    low, h = _lowest_text_row(appmod.make_image_b64(long_q, "곡", "가수", "gothic"))
    assert low < h - 20, f"글이 이미지 아래로 잘림(마지막 글자 줄 {low}/{h})"


def test_short_quote_unchanged_layout_runs():
    low, h = _lowest_text_row(appmod.make_image_b64("한 줄\n두 줄", "곡", "가수", "handwriting"))
    assert 0 < low < h


def test_extremely_long_quote_is_truncated_with_song_info_visible():
    long_q = "\n".join(["오늘도 천천히 걸어가는 당신의 하루를 응원합니다 정말로 그렇게 생각해요"] * 40)
    low, h = _lowest_text_row(appmod.make_image_b64(long_q, "곡", "가수", "gothic"))
    assert low < h - 20
