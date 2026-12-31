"""Local Vietnamese speech for Open WebUI, behind the audio endpoints of the OpenAI API."""

import hmac
import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from speech import SPEECH_RATE, Listener, Speaker, decode, encode, to_pcm

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log = logging.getLogger('voice-server')

MAX_UPLOAD_BYTES = 100 * 1024 * 1024
MODELS = [{'id': 'vieneu-v3-turbo', 'object': 'model'}, {'id': 'zipformer-vi', 'object': 'model'}]


def check_key(authorization: str | None = Header(default=None)) -> None:
    key = os.environ.get('VOICE_API_KEY')
    if key and not hmac.compare_digest((authorization or '').encode(), f'Bearer {key}'.encode()):
        raise HTTPException(401, 'The API key is wrong.')


class SpeechRequest(BaseModel):
    input: str = Field(min_length=1, max_length=20_000)
    voice: str | None = None
    response_format: str = 'mp3'


class SpeechResponse(StreamingResponse):
    """Stops generating as soon as the listener hangs up, instead of when Python collects the generator."""

    def __init__(self, chunks, **kwargs):
        super().__init__((to_pcm(chunk) for chunk in chunks), **kwargs)
        self.chunks = chunks

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await run_in_threadpool(self.chunks.close)


def create_app(speaker=None, listener=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.speaker = speaker or await run_in_threadpool(Speaker)
        app.state.listener = listener or await run_in_threadpool(Listener)
        yield

    app = FastAPI(title='Voice server', lifespan=lifespan)

    @app.exception_handler(HTTPException)
    async def openai_error(_request, error: HTTPException):
        return JSONResponse({'error': {'message': error.detail}}, status_code=error.status_code)

    @app.get('/health')
    def health():
        return {'status': 'ok'}

    @app.get('/v1/models', dependencies=[Depends(check_key)])
    def models():
        return {'object': 'list', 'data': MODELS}

    @app.get('/v1/audio/models', dependencies=[Depends(check_key)])
    def speech_models():
        return {'models': MODELS[:1]}

    # Open WebUI asks for the voices without a key.
    @app.get('/v1/audio/voices')
    def voices():
        return {'voices': app.state.speaker.voices()}

    @app.post('/v1/audio/speech', dependencies=[Depends(check_key)])
    def speech(request: SpeechRequest):
        if not request.input.strip():
            raise HTTPException(400, 'There is nothing to read.')
        kind = request.response_format.lower()
        if kind not in ('pcm', 'wav', 'mp3'):
            raise HTTPException(400, f'{kind} is not supported. Use pcm, wav, or mp3.')

        chunks = app.state.speaker.stream(request.input, request.voice)
        if kind == 'pcm':
            return SpeechResponse(
                chunks, media_type=f'audio/pcm;rate={SPEECH_RATE}', headers={'Cache-Control': 'no-store'}
            )
        parts = list(chunks)
        if not parts:
            raise HTTPException(422, 'The text has nothing that can be read aloud.')
        return Response(encode(parts, kind), media_type='audio/mpeg' if kind == 'mp3' else 'audio/wav')

    @app.post('/v1/audio/transcriptions', dependencies=[Depends(check_key)])
    def transcriptions(file: UploadFile = File(...)):
        data = file.file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, 'The recording is larger than 100 MB.')
        try:
            audio = decode(data)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        return {'text': app.state.listener.transcribe(audio)}

    return app


app = create_app()


if __name__ == '__main__':
    import uvicorn

    host = os.environ.get('HOST', '127.0.0.1')
    if host not in ('127.0.0.1', 'localhost', '::1') and not os.environ.get('VOICE_API_KEY'):
        log.warning('Anyone who can reach %s can use this server. Set VOICE_API_KEY to require a key.', host)
    uvicorn.run(app, host=host, port=int(os.environ.get('PORT', '8020')))
