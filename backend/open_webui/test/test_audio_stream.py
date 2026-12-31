"""Run with: python -m unittest open_webui.test.test_audio_stream (from backend/)."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from fastapi import HTTPException
from open_webui.routers import audio


class StreamSpeechTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.reply = lambda: web.Response(body=b'\x01\x00' * 4, headers={'Content-Type': 'audio/pcm;rate=16000'})
        self.received = None

        async def speech(request):
            self.received = await request.json()
            return self.reply()

        app = web.Application()
        app.router.add_post('/v1/audio/speech', speech)
        self.server = TestServer(app)
        await self.server.start_server()
        self.session = ClientSession()
        self.config = {
            'audio.tts.engine': 'openai',
            'audio.tts.model': 'vieneu',
            'audio.tts.voice': 'Trúc Ly',
            'audio.tts.openai.api_key': 'key',
            'audio.tts.openai.api_base_url': str(self.server.make_url('/v1')),
            'audio.tts.openai.params': {'speed': 1.1, 'response_format': 'mp3'},
        }
        for target, value in (
            ('Config', SimpleNamespace(get=AsyncMock(side_effect=lambda key, default=None: self.config.get(key, default)))),
            ('get_session', AsyncMock(return_value=self.session)),
            ('publish_event', AsyncMock()),
        ):
            patcher = patch.object(audio, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    async def asyncTearDown(self):
        await self.session.close()
        await self.server.close()

    async def stream(self, voice=None):
        form = audio.SpeechStreamForm(input='Xin chào', voice=voice)
        return await audio.stream_speech(None, form, user=SimpleNamespace(id='1', role='admin'))

    async def assert_status(self, code):
        with self.assertRaises(HTTPException) as caught:
            await self.stream()
        self.assertEqual(caught.exception.status_code, code)

    async def test_relays_pcm_and_its_rate(self):
        response = await self.stream()
        self.assertEqual(response.headers['content-type'], 'audio/pcm;rate=16000')
        self.assertEqual(b''.join([chunk async for chunk in response.body_iterator]), b'\x01\x00' * 4)
        self.assertEqual(self.received['voice'], 'Trúc Ly')
        self.assertEqual(self.received['speed'], 1.1)
        self.assertEqual(self.received['response_format'], 'pcm')

    async def test_callers_learn_when_to_use_the_other_route(self):
        self.reply = lambda: web.Response(body=b'ID3', headers={'Content-Type': 'audio/mpeg'})
        await self.assert_status(501)
        self.reply = lambda: web.json_response({'error': {'message': 'pcm is not supported'}}, status=400)
        await self.assert_status(501)
        self.config['audio.tts.engine'] = 'azure'
        await self.assert_status(501)

    async def test_other_failures_keep_their_status(self):
        self.reply = lambda: web.json_response({'error': {'message': 'busy'}}, status=429)
        await self.assert_status(429)
