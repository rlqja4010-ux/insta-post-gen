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
