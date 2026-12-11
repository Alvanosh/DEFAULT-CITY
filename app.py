#!/usr/bin/env python3
"""Default City marketing-site backend. Deliberately misconfigured for the CTF."""
import base64, hashlib, hmac, json, os, time
from http import cookies
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

ADMIN_USER = os.environ.get('ADMIN_USER', 'marketing_admin')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'LaunchDay2025!')
INTERNAL_API_TOKEN = os.environ.get('INTERNAL_API_TOKEN', 'dc_internal_7f4c9a2e')
CTF_FLAG = os.environ.get('CTF_FLAG', 'OXCODE{d3fault_c1ty_g1t_4rch4e0l0gy_6b91f2}')
SESSION_SECRET = os.environ.get('SESSION_SECRET', 'local-dev-session-secret-change-me').encode()

LOGIN_HTML = '''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Default City | Admin</title><link rel="stylesheet" href="/site.css"></head><body><main class="shell"><nav><a class="brand" href="/">DEFAULT CITY</a><span>INTERNAL CONSOLE</span></nav><section class="panel"><p class="eyebrow">MARKETING OPERATIONS</p><h1>Admin access</h1><p class="muted">Sign in to manage campaign previews and deployment status.</p><form method="post" action="/admin/login"><label>Username<input name="username" autocomplete="username" required></label><label>Password<input name="password" type="password" autocomplete="current-password" required></label><button>Sign in</button></form><p class="tiny">Production console · build 0.9.4-rc2</p></section></main></body></html>'''

DASH_HTML = '''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Default City | Admin</title><link rel="stylesheet" href="/site.css"></head><body><main class="shell"><nav><a class="brand" href="/">DEFAULT CITY</a><span>INTERNAL CONSOLE</span></nav><section class="panel"><p class="eyebrow">AUTHENTICATED SESSION</p><h1>Welcome, operator.</h1><p class="muted">Campaign preview services are online. Internal diagnostics remain enabled for launch support.</p><div class="links"><a href="/actuator/env">Runtime diagnostics</a><a href="/api/internal/preview">Internal preview API</a></div><p class="tiny">Remember to disable diagnostics after launch.</p><form method="post" action="/admin/logout"><button class="secondary">Sign out</button></form></section></main></body></html>'''


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()

def _session_value(username: str) -> str:
    payload = _b64(json.dumps({'u': username, 'iat': int(time.time())}, separators=(',', ':')).encode())
    sig = _b64(hmac.new(SESSION_SECRET, payload.encode(), hashlib.sha256).digest())
    return payload + '.' + sig

def _valid_session(environ):
    raw = environ.get('HTTP_COOKIE', '')
    jar = cookies.SimpleCookie();
    try: jar.load(raw)
    except Exception: return None
    if 'dc_session' not in jar: return None
    value = jar['dc_session'].value
    try:
        payload, sig = value.rsplit('.', 1)
        expected = _b64(hmac.new(SESSION_SECRET, payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected): return None
        data = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
        if time.time() - int(data['iat']) > 8 * 3600: return None
        return data['u']
    except Exception: return None

def _headers(start_response, status='200 OK', extra=None, origin=None):
    headers = [('Content-Type', 'application/json; charset=utf-8'), ('Cache-Control', 'no-store')]
    # Deliberately unsafe: reflect arbitrary origins while allowing credentials.
    # Literal ACAO '*' + credentials is rejected by browsers, so reflection models
    # the real-world wildcard-equivalent misconfiguration while keeping the PoC functional.
    if origin:
        headers += [('Access-Control-Allow-Origin', origin), ('Access-Control-Allow-Credentials', 'true'), ('Access-Control-Allow-Methods', 'GET, POST, OPTIONS'), ('Access-Control-Allow-Headers', 'Content-Type, X-Internal-Token'), ('Vary', 'Origin')]
    if extra: headers += extra
    start_response(status, headers)

def _json(start_response, payload, status='200 OK', origin=None, extra=None):
    _headers(start_response, status, extra, origin)
    return [json.dumps(payload).encode()]

def app(environ, start_response):
    method = environ['REQUEST_METHOD']; path = environ.get('PATH_INFO', '/')
    origin = environ.get('HTTP_ORIGIN')
    if method == 'OPTIONS' and path.startswith(('/actuator/', '/api/')):
        _headers(start_response, '204 No Content', [('Content-Length', '0')], origin)
        return [b'']
    if path == '/admin' and method == 'GET':
        if _valid_session(environ):
            start_response('200 OK', [('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store')]); return [DASH_HTML.encode()]
        start_response('200 OK', [('Content-Type','text/html; charset=utf-8')]); return [LOGIN_HTML.encode()]
    if path == '/admin/login' and method == 'POST':
        length = int(environ.get('CONTENT_LENGTH') or 0); body = environ['wsgi.input'].read(length).decode(errors='replace')
        form = parse_qs(body)
        user = form.get('username',[''])[0]; password = form.get('password',[''])[0]
        if hmac.compare_digest(user, ADMIN_USER) and hmac.compare_digest(password, ADMIN_PASSWORD):
            cookie = 'dc_session=' + _session_value(user) + '; Path=/; HttpOnly; SameSite=Lax'
            start_response('303 See Other', [('Location','/admin'),('Set-Cookie',cookie),('Cache-Control','no-store')]); return [b'']
        start_response('401 Unauthorized', [('Content-Type','text/html; charset=utf-8')]); return [b'<h1>Invalid credentials</h1><a href="/admin">Try again</a>']
    if path == '/admin/logout' and method == 'POST':
        start_response('303 See Other', [('Location','/admin'),('Set-Cookie','dc_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax')]); return [b'']
    if path == '/wp-admin' or path.startswith('/wp-admin/'):
        return _json(start_response, {'error':'WordPress is not installed on Default City','status':'not_found'}, '404 Not Found')
    if path == '/actuator' or path == '/actuator/':
        return _json(start_response, {'_links':{'self':'/actuator','env':'/actuator/env','health':'/actuator/health'}}, origin=origin)
    if path == '/actuator/health':
        return _json(start_response, {'status':'UP','components':{'db':{'status':'UP'},'campaign-preview':{'status':'UP'}}}, origin=origin)
    if path == '/actuator/env':
        if not _valid_session(environ): return _json(start_response, {'error':'authentication_required'}, '401 Unauthorized', origin)
        # Intentionally leaks an internal service token, but never the CTF flag.
        return _json(start_response, {'activeProfiles':['production'],'propertySources':[{'name':'systemEnvironment','properties':{'INTERNAL_API_TOKEN':{'value':INTERNAL_API_TOKEN},'APP_BUILD':{'value':'0.9.4-rc2'}}}]}, origin=origin)
    if path == '/api/internal/preview':
        if not _valid_session(environ): return _json(start_response, {'error':'authentication_required'}, '401 Unauthorized', origin)
        token = environ.get('HTTP_X_INTERNAL_TOKEN','')
        if not hmac.compare_digest(token, INTERNAL_API_TOKEN): return _json(start_response, {'error':'invalid_internal_token'}, '403 Forbidden', origin)
        return _json(start_response, {'preview':'campaign-cache-online','service':'internal-preview','message':'Token accepted.'}, origin=origin)
    if path == '/api/admin/flag':
        if not _valid_session(environ): return _json(start_response, {'error':'authentication_required'}, '401 Unauthorized', origin)
        token = environ.get('HTTP_X_INTERNAL_TOKEN','')
        if not hmac.compare_digest(token, INTERNAL_API_TOKEN): return _json(start_response, {'error':'invalid_internal_token'}, '403 Forbidden', origin)
        return _json(start_response, {'flag':CTF_FLAG,'message':'Authorized campaign export.'}, origin=origin)
    if path == '/health': return _json(start_response, {'status':'ok'})
    return _json(start_response, {'error':'not_found','path':path}, '404 Not Found')

if __name__ == '__main__':
    make_server('0.0.0.0', int(os.environ.get('PORT','8000')), app).serve_forever()
