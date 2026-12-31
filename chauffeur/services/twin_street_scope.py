"""Streaming ASGI prefix scope; authorization uses the routed template later."""
import re
from urllib.parse import quote, urlsplit, urlunsplit
from starlette.responses import JSONResponse
from services.twin_street_houses import workspace, builtins

MESSAGE = 'This is not available while editing a street house.'
WRITES = {
    ('POST', '/api/house/editor/op'), ('POST', '/api/house/editor/edit'),
    ('POST', '/api/house/editor/session'), ('POST', '/api/house/twin/revert'),
}
# Exact route identities: adding a route never silently opts it into a workspace.
READS = {
    '/house/editor', '/api/house/editor/state', '/api/house/editor/library',
    '/api/house/twin', '/api/house/twin/revision', '/api/house/twin/rounds/{round_id}',
    '/api/house/twin/fixes', '/api/house/twin/stage',
    '/api/house/twin/street-houses', '/api/house/twin/street-houses/{id}/{rev}.bin',
}


READS.update({
    '/api/house/editor/plant-mixes',
    '/api/house/editor/plants',
    '/api/house/materials',
    '/api/house/materials/sources/{source}',
    '/api/house/materials/sources/{source}/{source_id}/thumb',
    '/api/house/materials/{id}',
    '/api/house/models',
    '/api/house/models/sources/{source}',
    '/api/house/models/sources/{source}/{source_id}/thumb',
    '/api/house/models/{asset_id}',
    '/api/house/twin/imports',
    '/api/house/twin/imports/{asset_id}/{name:path}',
    '/api/house/twin/kit/{kit_id}',
    '/api/house/twin/library/{asset_id}/{name:path}',
    '/api/house/twin/materials/manifest',
    '/api/house/twin/materials/{id}/{file:path}',
    '/api/house/twin/plant-mixes',
    '/api/house/twin/plants',
    '/api/stream',
})
WRITES.update({
    ('DELETE', '/api/house/editor/imports/uploads/{upload_id}'),
    ('DELETE', '/api/house/editor/imports/{asset_id}'),
    ('DELETE', '/api/house/materials/{id}'),
    ('DELETE', '/api/house/materials/{id}/maps/{slot}'),
    ('PATCH', '/api/house/editor/imports/{asset_id}'),
    ('PATCH', '/api/house/editor/plant-mixes/{mix_id}'),
    ('PATCH', '/api/house/editor/plants/{plant_id}'),
    ('PATCH', '/api/house/materials/{id}'),
    ('PATCH', '/api/house/models/{asset_id}'),
    ('POST', '/api/house/editor/imports'),
    ('POST', '/api/house/editor/imports/uploads'),
    ('POST', '/api/house/editor/imports/uploads/{upload_id}/finish'),
    ('POST', '/api/house/editor/plant-mixes'),
    ('POST', '/api/house/editor/plant-mixes/{mix_id}/duplicate'),
    ('POST', '/api/house/editor/plants'),
    ('POST', '/api/house/editor/plants/{plant_id}/duplicate'),
    ('POST', '/api/house/materials'),
    ('POST', '/api/house/materials/{id}/duplicate'),
    ('POST', '/api/house/materials/{id}/maps/{slot}'),
    ('POST', '/api/house/materials/{id}/redo'),
    ('POST', '/api/house/materials/{id}/reset'),
    ('POST', '/api/house/materials/{id}/undo'),
    ('POST', '/api/house/models/{asset_id}/redo'),
    ('POST', '/api/house/models/{asset_id}/reset'),
    ('POST', '/api/house/models/{asset_id}/undo'),
    ('PUT', '/api/house/editor/imports/uploads/{upload_id}/{index}'),
})


def allowed(method, template):
    if method == 'GET':
        return template in READS or template == '/static'
    return (method, template) in WRITES


def _scope_location(location, root, ident, host):
    parts = urlsplit(location)
    prefix = f'/house/street/{ident}'
    if parts.netloc and host and parts.netloc.lower() != host.lower():
        return f'{root}{prefix}/house/editor'
    path = parts.path or '/'
    if root and (path == root or path.startswith(root + '/')):
        rel = path[len(root):] or '/'
    else:
        rel = path
    if rel != prefix and not rel.startswith(prefix + '/'):
        if not rel.startswith('/'):
            rel = '/' + rel
        return urlunsplit((parts.scheme, parts.netloc, root + prefix + rel, parts.query, parts.fragment))
    return location


class StreetScopeMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope, receive, send)
        path = scope['path']
        root = scope.get('root_path', '').rstrip('/')
        relative = path[len(root):] if root and path.startswith(root + '/') else path
        match = re.fullmatch(r'/house/street/([a-z0-9_-]{1,48})(/.*)', relative)
        if not match:
            if relative.startswith('/house/street/'):
                if scope['type'] == 'websocket':
                    return await send({'type': 'websocket.close', 'code': 1008})
                return await JSONResponse({'detail': 'No such street house.'}, status_code=404)(scope, receive, send)
            return await self.app(scope, receive, send)
        if scope['type'] == 'websocket':
            return await send({'type': 'websocket.close', 'code': 1008})
        ident, rest = match.groups()
        if rest == '/house/editor/':
            rest = '/house/editor'
        if ident not in builtins():
            return await JSONResponse({'detail': 'No such street house.'}, status_code=404)(scope, receive, send)
        if rest.endswith('/'):
            return await JSONResponse({'detail': 'Not found.'}, status_code=404)(scope, receive, send)
        raw = scope.get('raw_path', path.encode('utf-8'))
        marker = b'/house/street/' + ident.encode('ascii')
        raw = raw.split(marker, 1)[-1] if marker in raw else quote(rest, safe='/').encode('ascii')
        if rest == '/house/editor' and raw == b'/house/editor/':
            raw = b'/house/editor'
        child = dict(scope, path=rest, raw_path=raw)
        host = next((v.decode('latin-1') for k, v in scope.get('headers', ()) if k.lower() == b'host'), '')

        async def scoped_send(message):
            if message['type'] == 'http.response.start' and 300 <= message.get('status', 0) < 400:
                headers = []
                for k, v in message.get('headers', ()):
                    if k.lower() == b'location':
                        v = _scope_location(v.decode('latin-1'), root, ident, host).encode('latin-1')
                    headers.append((k, v))
                message = {**message, 'headers': headers}
            await send(message)

        token = workspace.set(ident)
        try:
            await self.app(child, receive, scoped_send)
        finally:
            workspace.reset(token)
