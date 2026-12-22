"""Browse a SkillHub registry and fetch skill packages from it.

The browser never talks to SkillHub: requests go through here, so the token stays on the server.
Packages are handed back as they are; importing one goes through the ordinary skill import.
"""

import asyncio
import json
import logging
from typing import Annotated, Literal
from urllib.parse import quote, urlencode

import aiohttp
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import Response
from open_webui.env import AIOHTTP_CLIENT_SESSION_SSL, SKILLHUB_TOKEN, SKILLHUB_URL
from open_webui.models.config import Config
from open_webui.utils.access_control import has_permission
from open_webui.utils.auth import get_verified_user
from open_webui.utils.session_pool import get_session
from open_webui.utils.skill_files import MAX_IMPORT_BYTES
from yarl import URL

log = logging.getLogger(__name__)

router = APIRouter()

PAGE_SIZE = 24
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_README_BYTES = 1024 * 1024

# One path segment: dot segments would climb out of the skill's own path.
Segment = Annotated[str, Path(max_length=255, pattern=r'^[^/\\\x00-\x1f]*[^/\\\x00-\x1f.][^/\\\x00-\x1f]*$')]


async def require(user, *permissions: str):
    if user.role == 'admin':
        return
    allowed = await Config.get('user.permissions')
    for permission in permissions:
        if not await has_permission(user.id, permission, allowed):
            raise HTTPException(403, 'You do not have permission to access this resource.')


async def fetch(path: str, params: dict | None = None, *, limit: int = MAX_JSON_BYTES, timeout: int = 20) -> bytes:
    if not SKILLHUB_URL:
        raise HTTPException(503, 'SkillHub is not configured')
    query = urlencode({k: v for k, v in (params or {}).items() if v not in (None, '')})
    url = URL(f'{SKILLHUB_URL}{path}{"?" + query if query else ""}', encoded=True)
    # aiohttp drops Authorization when a download redirects to another host.
    headers = {'Authorization': f'Bearer {SKILLHUB_TOKEN}'} if SKILLHUB_TOKEN else {}
    try:
        async with (await get_session()).get(
            url, headers=headers, ssl=AIOHTTP_CLIENT_SESSION_SSL, timeout=aiohttp.ClientTimeout(total=timeout)
        ) as response:
            if response.status == 404:
                raise HTTPException(404, 'Skill not found on SkillHub')
            if response.status == 429:
                raise HTTPException(429, 'SkillHub is receiving too many requests. Please try again shortly.')
            if response.status in (401, 403):
                raise HTTPException(502, 'SkillHub refused access. Check SKILLHUB_TOKEN.')
            if response.status != 200:
                raise HTTPException(502, f'SkillHub returned an error ({response.status})')
            data = bytearray()
            async for chunk in response.content.iter_chunked(64 * 1024):
                data.extend(chunk)
                if len(data) > limit:
                    raise HTTPException(413, 'The SkillHub response is too large')
            return bytes(data)
    except (TimeoutError, aiohttp.ClientError) as error:
        log.warning('SkillHub request failed: %s', type(error).__name__)
        raise HTTPException(502, 'Could not reach SkillHub') from error


async def fetch_data(path: str, params: dict | None = None):
    """The `data` of SkillHub's `{code, msg, data}` envelope."""
    try:
        payload = json.loads(await fetch(path, params))
        if payload['code'] != 0:
            raise HTTPException(502, f'SkillHub: {payload.get("msg") or payload["code"]}')
        return payload['data']
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(502, 'SkillHub returned an unexpected response') from error


def skill_path(namespace: str, slug: str) -> str:
    return f'/api/web/skills/{quote(namespace, safe="")}/{quote(slug, safe="")}'


def summary(skill: dict) -> dict:
    version = skill.get('publishedVersion') or skill.get('headlineVersion') or {}
    return {
        'namespace': skill.get('namespace'),
        'slug': skill.get('slug'),
        'name': skill.get('displayName') or skill.get('slug'),
        'description': skill.get('summary') or '',
        'downloads': skill.get('downloadCount') or 0,
        'stars': skill.get('starCount') or 0,
        'updated_at': skill.get('updatedAt'),
        'version': version.get('version'),
    }


@router.get('/')
async def get_skillhub(user=Depends(get_verified_user)):
    await require(user, 'workspace.skills')
    return {'enabled': bool(SKILLHUB_URL), 'url': SKILLHUB_URL or None}


@router.get('/skills')
async def search_skills(
    q: str = Query('', max_length=200),
    sort: Literal['relevance', 'newest', 'downloads'] = 'downloads',
    page: int = Query(1, ge=1, le=10000),
    user=Depends(get_verified_user),
):
    await require(user, 'workspace.skills')
    data = await fetch_data(
        '/api/web/skills', {'q': q.strip(), 'sort': sort, 'page': str(page - 1), 'size': str(PAGE_SIZE)}
    )
    return {
        'items': [summary(skill) for skill in data.get('items') or []],
        'total': data.get('total') or 0,
        'per_page': PAGE_SIZE,
    }


@router.get('/skills/{namespace}/{slug}')
async def get_skill(namespace: Segment, slug: Segment, user=Depends(get_verified_user)):
    await require(user, 'workspace.skills')
    path = skill_path(namespace, slug)
    skill = await fetch_data(path)
    result = {**summary(skill), 'owner': skill.get('ownerDisplayName'), 'files': [], 'content': None}
    if result['version']:
        version = f'{path}/versions/{quote(result["version"], safe="")}'
        files, content = await asyncio.gather(
            fetch_data(f'{version}/files'),
            fetch(f'{version}/file', {'path': 'SKILL.md'}, limit=MAX_README_BYTES),
            return_exceptions=True,
        )
        # The preview is a courtesy: a skill without one can still be looked up.
        if isinstance(files, list):
            result['files'] = [
                {'path': file.get('filePath') or file.get('path'), 'size': file.get('fileSize') or file.get('size')}
                for file in files
            ]
        if isinstance(content, bytes):
            result['content'] = content.decode('utf-8', 'replace')
    return result


@router.get('/skills/{namespace}/{slug}/download')
async def download_skill(
    namespace: Segment,
    slug: Segment,
    version: str | None = Query(None, max_length=255, pattern=r'^[^/\\\x00-\x1f]*[^/\\\x00-\x1f.][^/\\\x00-\x1f]*$'),
    user=Depends(get_verified_user),
):
    await require(user, 'workspace.skills', 'workspace.skills_import')
    path = skill_path(namespace, slug)
    if version:
        path += f'/versions/{quote(version, safe="")}'
    data = await fetch(f'{path}/download', limit=MAX_IMPORT_BYTES, timeout=60)
    if not data.startswith(b'PK'):
        raise HTTPException(502, 'SkillHub returned an unexpected response')
    return Response(data, media_type='application/zip')
