"""The two models behind the voice server: VieNeu-TTS to speak, Zipformer to listen."""

import io
import logging
import os
import re
import subprocess
import threading
import time
from collections.abc import Iterator

# numpy would spin a thread on every core for the small sums between two steps of the voice
# model. That slows the model down three times. It only counts before numpy is imported.
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')

import numpy as np
import soundfile as sf
import soxr

log = logging.getLogger('voice-server')

MODEL_RATE = 48_000
# The rate of OpenAI's `pcm` format, which clients assume when no header names another.
SPEECH_RATE = 24_000
LISTEN_RATE = 16_000

STT_REPO = 'csukuangfj/sherpa-onnx-zipformer-vi-int8-2025-04-20'
STT_FILES = {
    'encoder': 'encoder-epoch-12-avg-8.int8.onnx',
    'decoder': 'decoder-epoch-12-avg-8.onnx',
    'joiner': 'joiner-epoch-12-avg-8.int8.onnx',
    'tokens': 'tokens.txt',
}

# The recogniser reads a whole clip at once, so long recordings are cut at a pause first.
MAX_CLIP_SECONDS = 25
MIN_CLIP_SECONDS = 15


def has_vnni() -> bool:
    """The int8 voice model garbles speech on a CPU without VNNI."""
    try:
        with open('/proc/cpuinfo', encoding='utf-8') as f:
            return re.search(r'\bavx(512)?_vnni\b', f.read()) is not None
    except OSError:
        return False


class Speaker:
    """VieNeu-TTS v3 Turbo."""

    def __init__(self):
        from vieneu import Vieneu

        precision = os.environ.get('VOICE_TTS_PRECISION') or ('int8' if has_vnni() else 'fp32')
        started = time.perf_counter()
        self.tts = Vieneu(
            precision=precision,
            backend=os.environ.get('VOICE_TTS_BACKEND', 'auto'),
            # More threads than this do not speak any faster.
            threads=int(os.environ.get('VOICE_TTS_THREADS', '4')),
        )
        requested = os.environ.get('VOICE_TTS_DEFAULT', 'Trúc Ly')
        self.default_voice = self.tts.resolve_voice_name(requested) or self.tts.list_preset_voices()[0][1]
        # int8 keeps two replies in real time on a desktop CPU, fp32 only one.
        self.slots = threading.BoundedSemaphore(
            int(os.environ.get('VOICE_TTS_STREAMS', '2' if precision == 'int8' else '1'))
        )
        # The first run compiles the graphs. Do it here, not in someone's first call.
        for _ in self.tts.infer_stream('Xin chào.', voice=self.default_voice):
            pass
        log.info('Speech ready in %.1fs (%s, %s)', time.perf_counter() - started, self.tts.backend, precision)

    def voices(self) -> list[dict]:
        voices = []
        for name, preset in self.tts._preset_voices.items():
            # Described as "Nữ · Bắc · Phong cách tự nhiên".
            gender, _, rest = preset.get('description', '').partition(' · ')
            region = rest.partition(' · ')[0]
            voices.append({'id': name, 'name': f'{name} ({gender}, miền {region})' if region else name})
        voices.sort(key=lambda voice: (voice['id'] != self.default_voice, voice['id']))
        return voices

    def resolve(self, voice: str | None) -> str:
        """People keep the voice they picked for another engine, so an unknown one is not an error."""
        name = self.tts.resolve_voice_name(voice) if voice else None
        if voice and not name:
            log.info('Voice %r does not exist, using %s', voice, self.default_voice)
        return name or self.default_voice

    def stream(self, text: str, voice: str | None) -> Iterator[np.ndarray]:
        """Yield float32 audio at SPEECH_RATE as it is generated."""
        resampler = soxr.ResampleStream(MODEL_RATE, SPEECH_RATE, 1, dtype='float32')
        started = time.perf_counter()
        first = None
        samples = 0
        with self.slots:
            audio = self.tts.infer_stream(text, voice=self.resolve(voice))
            try:
                for chunk in audio:
                    if chunk is None or not len(chunk):
                        continue
                    out = resampler.resample_chunk(np.asarray(chunk, dtype=np.float32).reshape(-1))
                    if len(out):
                        first = first or time.perf_counter() - started
                        samples += len(out)
                        yield out
                tail = resampler.resample_chunk(np.zeros(0, dtype=np.float32), last=True)
                if len(tail):
                    samples += len(tail)
                    yield tail
            finally:
                audio.close()
                log.info(
                    'Spoke %.1fs in %.1fs, first sound after %.2fs',
                    samples / SPEECH_RATE,
                    time.perf_counter() - started,
                    first or 0,
                )


class Listener:
    """Zipformer trained on Vietnamese speech, run by sherpa-onnx."""

    def __init__(self):
        import sherpa_onnx
        from huggingface_hub import hf_hub_download

        started = time.perf_counter()
        self.recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            **{part: hf_hub_download(STT_REPO, name) for part, name in STT_FILES.items()},
            num_threads=int(os.environ.get('VOICE_STT_THREADS', '4')),
        )
        log.info('Listening ready in %.1fs', time.perf_counter() - started)

    def transcribe(self, audio: np.ndarray) -> str:
        texts = []
        for clip in split_at_pauses(audio, LISTEN_RATE):
            stream = self.recognizer.create_stream()
            stream.accept_waveform(LISTEN_RATE, clip)
            self.recognizer.decode_stream(stream)
            texts.append(stream.result.text.strip())
        return readable(' '.join(filter(None, texts)))


def readable(text: str) -> str:
    """The recogniser answers in capitals without punctuation."""
    text = ' '.join(text.split()).lower()
    return text[:1].upper() + text[1:]


def split_at_pauses(audio: np.ndarray, rate: int) -> Iterator[np.ndarray]:
    window = rate // 5
    while len(audio) > MAX_CLIP_SECONDS * rate:
        start = MIN_CLIP_SECONDS * rate
        search = audio[start : MAX_CLIP_SECONDS * rate]
        frames = search[: len(search) // window * window].reshape(-1, window)
        quietest = int(np.argmin(np.square(frames).mean(axis=1)))
        cut = start + quietest * window + window // 2
        yield audio[:cut]
        audio = audio[cut:]
    if len(audio):
        yield audio


def decode(data: bytes) -> np.ndarray:
    """Any recording as mono float32 at LISTEN_RATE."""
    try:
        audio, rate = sf.read(io.BytesIO(data), dtype='float32', always_2d=True)
    except sf.LibsndfileError:
        # Browsers also record WebM and MP4, which libsndfile cannot open.
        command = ['ffmpeg', '-v', 'error', '-i', 'pipe:0', '-ac', '1', '-ar', str(LISTEN_RATE), '-f', 'f32le', '-']
        try:
            result = subprocess.run(command, input=data, capture_output=True, check=True, timeout=120)
        except FileNotFoundError:
            raise ValueError('This recording needs ffmpeg, which is not installed.') from None
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise ValueError('The recording could not be read.') from None
        return np.frombuffer(result.stdout, dtype=np.float32)
    mono = audio.mean(axis=1)
    return mono if rate == LISTEN_RATE else soxr.resample(mono, rate, LISTEN_RATE)


def to_pcm(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1, 1) * 32767).astype('<i2').tobytes()


def encode(chunks: list[np.ndarray], kind: str) -> bytes:
    audio = np.concatenate(chunks)
    out = io.BytesIO()
    sf.write(out, audio, SPEECH_RATE, format=kind.upper())
    return out.getvalue()
