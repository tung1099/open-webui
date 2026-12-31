import io

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from server import create_app
from speech import LISTEN_RATE, SPEECH_RATE, decode, readable, split_at_pauses


class FakeSpeaker:
    def __init__(self):
        self.closed = False

    def voices(self):
        return [{'id': 'Trúc Ly', 'name': 'Trúc Ly (Nữ miền Bắc)'}]

    def stream(self, text, voice):
        try:
            for _ in range(3):
                yield np.full(SPEECH_RATE // 10, 0.5, dtype=np.float32)
        finally:
            self.closed = True


class FakeListener:
    def transcribe(self, audio):
        return f'{len(audio) / LISTEN_RATE:.1f}'


@pytest.fixture
def speaker():
    return FakeSpeaker()


@pytest.fixture
def client(speaker):
    with TestClient(create_app(speaker, FakeListener())) as client:
        yield client


def wav(seconds, rate):
    out = io.BytesIO()
    sf.write(out, np.zeros((int(seconds * rate), 2), dtype=np.float32), rate, format='WAV')
    return out.getvalue()


def test_pcm_names_its_rate(client, speaker):
    reply = client.post('/v1/audio/speech', json={'input': 'Xin chào', 'response_format': 'pcm'})
    assert reply.headers['content-type'] == f'audio/pcm;rate={SPEECH_RATE}'
    assert len(reply.content) == 3 * (SPEECH_RATE // 10) * 2
    assert speaker.closed


def test_speech_is_mp3_by_default(client):
    reply = client.post('/v1/audio/speech', json={'input': 'Xin chào'})
    assert reply.headers['content-type'] == 'audio/mpeg'
    assert sf.info(io.BytesIO(reply.content)).format == 'MP3'


def test_errors_have_the_shape_open_webui_reads(client):
    reply = client.post('/v1/audio/speech', json={'input': 'Xin chào', 'response_format': 'opus'})
    assert reply.status_code == 400
    assert 'opus' in reply.json()['error']['message']
    reply = client.post('/v1/audio/transcriptions', files={'file': ('a.wav', b'not audio')})
    assert reply.status_code == 400
    assert reply.json()['error']['message']


def test_a_key_is_required_once_set(client, monkeypatch):
    monkeypatch.setenv('VOICE_API_KEY', 'secret')
    assert client.post('/v1/audio/speech', json={'input': 'a'}).status_code == 401
    assert client.get('/v1/models', headers={'Authorization': 'Bearer secret'}).status_code == 200
    assert client.get('/v1/audio/voices').status_code == 200


def test_recordings_are_converted_to_what_the_recogniser_expects(client):
    reply = client.post('/v1/audio/transcriptions', files={'file': ('a.wav', wav(1.5, 44_100))})
    assert reply.json() == {'text': '1.5'}
    assert decode(wav(1, 48_000)).ndim == 1


def test_long_recordings_are_cut_at_the_pause_without_losing_audio():
    audio = np.random.default_rng(0).normal(0, 0.2, 60 * LISTEN_RATE).astype(np.float32)
    audio[20 * LISTEN_RATE : 21 * LISTEN_RATE] = 0
    clips = list(split_at_pauses(audio, LISTEN_RATE))
    assert 20 * LISTEN_RATE <= len(clips[0]) <= 21 * LISTEN_RATE
    assert all(len(clip) <= 25 * LISTEN_RATE for clip in clips)
    assert np.array_equal(np.concatenate(clips), audio)


def test_transcripts_are_not_in_capitals():
    assert readable('MỘT TÔ  BÚN') == 'Một tô bún'
    assert readable('') == ''
