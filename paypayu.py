import aiohttp
import asyncio
import datetime
import json
import os
import re
import uuid as uuid_module
try:
    import secure_storage as _secure_storage
except ImportError:
    _secure_storage = None
try:
    from useragent_changer import UserAgent
    ua = UserAgent('iphone')
except Exception:

    class _FallbackUA:

        def set(self):
            return 'Mozilla/5.0 (Linux; Android 16; Pixel 6a Build/CP1A.260305.018) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Mobile Safari/537.36'
    ua = _FallbackUA()
PROXY_FILE = 'proxy_data.json'
REQUEST_TIMEOUT = 30

def load_proxy():
    if os.path.exists(PROXY_FILE):
        try:
            if _secure_storage is not None:
                with _secure_storage.open(PROXY_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            else:
                with open(PROXY_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            return data.get('proxy_url') or ''
        except Exception:
            pass
    return ''

def save_proxy(proxy_url: str):
    if _secure_storage is not None:
        with _secure_storage.open(PROXY_FILE, 'w', encoding='utf-8') as f:
            json.dump({'proxy_url': proxy_url}, f, indent=4, ensure_ascii=False)
        return
    with open(PROXY_FILE, 'w', encoding='utf-8') as f:
        json.dump({'proxy_url': proxy_url}, f, indent=4, ensure_ascii=False)
import base64
import hashlib
import itertools
import random
import re
import time
WAF_COOKIE = ''
WAF_UA = 'Mozilla/5.0 (Linux; Android 16; Pixel 6a Build/CP1A.260305.018; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/136.0.0.0 Mobile Safari/537.36'
_WAF_ORIGIN = 'https://www.paypay.ne.jp/'
_WAF_CHALLENGE_PAGE = 'https://www.paypay.ne.jp/portal/oauth2/sign-in?client_id=pay2-mobile-app-client&mode=landing'
_WAF_AES_KEY = bytes.fromhex('6f71a512b1e035eaab53d8be73120d3fb68a0ca346b9560aab3e5cdf753d5e98')

class WafChallenge(RuntimeError):
    pass

def _aes_encrypt(plaintext: bytes) -> str:
    iv = os.urandom(12)
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        blob = AESGCM(_WAF_AES_KEY).encrypt(iv, plaintext, None)
        tag, cipher_bytes = (blob[-16:], blob[:-16])
    except ImportError:
        from Crypto.Cipher import AES
        cipher = AES.new(_WAF_AES_KEY, AES.MODE_GCM, nonce=iv)
        cipher_bytes, tag = cipher.encrypt_and_digest(plaintext)
    return '%s::%s::%s' % (base64.b64encode(iv).decode(), tag.hex(), cipher_bytes.hex())

def _check_pow(difficulty, hex_hash):
    return int(hex_hash, 16) >> len(hex_hash) * 4 - difficulty == 0

def _check_scrypt(digest, difficulty):
    full, rem = divmod(difficulty, 8)
    if digest[:full] != b'\x00' * full:
        return False
    return not (rem and digest[full] >> 8 - rem)

def _scrypt_nonce(challenge_input, checksum, difficulty):
    salt = checksum.encode('utf-8')
    for nonce in itertools.count(0):
        password = (challenge_input + checksum + str(nonce)).encode('utf-8')
        digest = hashlib.scrypt(password, salt=salt, n=128, r=8, p=1, dklen=16)
        if _check_scrypt(digest, difficulty):
            return str(nonce)

def _sha256_pow(challenge_input, checksum, difficulty):
    base = challenge_input + checksum
    nonce = 0
    while True:
        digest = hashlib.sha256((base + str(nonce)).encode('utf-8')).digest()
        hex_hash = ''.join(('%08x' % int.from_bytes(digest[i:i + 4], 'big') for i in range(0, 16, 4)))
        if _check_pow(difficulty, hex_hash):
            return str(nonce)
        nonce += 1

def _bandwidth(challenge_input, checksum, difficulty):
    sizes = {1: 1024, 2: 10 * 1024, 3: 100 * 1024, 4: 1048576, 5: 10 * 1048576}
    return base64.b64encode(bytes(sizes.get(difficulty, 0))).decode('utf-8')
_CHALLENGE_TYPES = {'h72f957df656e80ba55f5d8ce2e8c7ccb59687dba3bfb273d54b08a261b2f3002': _scrypt_nonce, 'h7b0c470f0cfe3a80a9e26526ad185f484f6817d0832712a4a37a908786a6a67f': _sha256_pow, 'ha9faaffd31b4d5ede2a2e19d2d7fd525f66fee61911511960dcbb52d3c48ce25': _bandwidth}
_MP_CHALLENGE = 'ha9faaffd31b4d5ede2a2e19d2d7fd525f66fee61911511960dcbb52d3c48ce25'
_ALPHABET = '0123456789abcdef'
_IEEE_POLYNOMIAL = 3988292384

def _crc_table():
    table = []
    for i in range(256):
        value = i
        for _ in range(8):
            value = value >> 1 ^ _IEEE_POLYNOMIAL if value & 1 else value >> 1
        table.append(value)
    return table
_CRC_TABLE = _crc_table()

def _calculate_crc(data):
    value = 0 ^ 4294967295
    for char in data:
        value = (value & 4294967295) >> 8 ^ _CRC_TABLE[255 & (value ^ ord(char))]
    result = 4294967295 ^ value
    return result - 4294967296 if result >= 2147483648 else result

def _encode_number(number):
    number &= 4294967295
    return ''.join((_ALPHABET[number >> shift & 15] for shift in (28, 24, 20, 16, 12, 8, 4, 0))).upper()
_GPUS = [{'vendor': 'Google Inc. (Apple)', 'model': 'ANGLE (Apple, ANGLE Metal Renderer: Apple M2 Pro, Unspecified Version)', 'extensions': ['ANGLE_instanced_arrays', 'EXT_blend_minmax', 'EXT_clip_control', 'EXT_color_buffer_half_float', 'EXT_depth_clamp', 'EXT_disjoint_timer_query', 'EXT_float_blend', 'EXT_frag_depth', 'EXT_polygon_offset_clamp', 'EXT_shader_texture_lod', 'EXT_texture_compression_bptc', 'EXT_texture_compression_rgtc', 'EXT_texture_filter_anisotropic', 'EXT_texture_mirror_clamp_to_edge', 'EXT_sRGB', 'KHR_parallel_shader_compile', 'OES_element_index_uint', 'OES_fbo_render_mipmap', 'OES_standard_derivatives', 'OES_texture_float', 'OES_texture_float_linear', 'OES_texture_half_float', 'OES_texture_half_float_linear', 'OES_vertex_array_object', 'WEBGL_blend_func_extended', 'WEBGL_color_buffer_float', 'WEBGL_compressed_texture_astc', 'WEBGL_compressed_texture_etc', 'WEBGL_compressed_texture_etc1', 'WEBGL_compressed_texture_pvrtc', 'WEBGL_compressed_texture_s3tc', 'WEBGL_compressed_texture_s3tc_srgb', 'WEBGL_debug_renderer_info', 'WEBGL_debug_shaders', 'WEBGL_depth_texture', 'WEBGL_draw_buffers', 'WEBGL_lose_context', 'WEBGL_multi_draw', 'WEBGL_polygon_mode']}, {'vendor': 'Google Inc. (AMD)', 'model': 'ANGLE (AMD, AMD Radeon(TM) Graphics (0x00001681) Direct3D11 vs_5_0 ps_5_0, D3D11)', 'extensions': ['ANGLE_instanced_arrays', 'EXT_blend_minmax', 'EXT_clip_control', 'EXT_color_buffer_half_float', 'EXT_depth_clamp', 'EXT_disjoint_timer_query', 'EXT_float_blend', 'EXT_frag_depth', 'EXT_polygon_offset_clamp', 'EXT_shader_texture_lod', 'EXT_texture_compression_bptc', 'EXT_texture_compression_rgtc', 'EXT_texture_filter_anisotropic', 'EXT_texture_mirror_clamp_to_edge', 'EXT_sRGB', 'KHR_parallel_shader_compile', 'OES_element_index_uint', 'OES_fbo_render_mipmap', 'OES_standard_derivatives', 'OES_texture_float', 'OES_texture_float_linear', 'OES_texture_half_float', 'OES_texture_half_float_linear', 'OES_vertex_array_object', 'WEBGL_blend_func_extended', 'WEBGL_color_buffer_float', 'WEBGL_compressed_texture_s3tc', 'WEBGL_compressed_texture_s3tc_srgb', 'WEBGL_debug_renderer_info', 'WEBGL_debug_shaders', 'WEBGL_depth_texture', 'WEBGL_draw_buffers', 'WEBGL_lose_context', 'WEBGL_multi_draw', 'WEBGL_polygon_mode']}, {'vendor': 'Google Inc. (Intel)', 'model': 'ANGLE (Intel, Intel(R) Iris(R) Xe Graphics (0x00009A49) Direct3D11 vs_5_0 ps_5_0, D3D11)', 'extensions': ['ANGLE_instanced_arrays', 'EXT_blend_minmax', 'EXT_clip_control', 'EXT_color_buffer_half_float', 'EXT_depth_clamp', 'EXT_disjoint_timer_query', 'EXT_float_blend', 'EXT_frag_depth', 'EXT_polygon_offset_clamp', 'EXT_shader_texture_lod', 'EXT_texture_compression_bptc', 'EXT_texture_compression_rgtc', 'EXT_texture_filter_anisotropic', 'EXT_texture_mirror_clamp_to_edge', 'EXT_sRGB', 'KHR_parallel_shader_compile', 'OES_element_index_uint', 'OES_fbo_render_mipmap', 'OES_standard_derivatives', 'OES_texture_float', 'OES_texture_float_linear', 'OES_texture_half_float', 'OES_texture_half_float_linear', 'OES_vertex_array_object', 'WEBGL_blend_func_extended', 'WEBGL_color_buffer_float', 'WEBGL_compressed_texture_s3tc', 'WEBGL_compressed_texture_s3tc_srgb', 'WEBGL_debug_renderer_info', 'WEBGL_debug_shaders', 'WEBGL_depth_texture', 'WEBGL_draw_buffers', 'WEBGL_lose_context', 'WEBGL_multi_draw', 'WEBGL_polygon_mode']}, {'vendor': 'Google Inc. (Intel)', 'model': 'ANGLE (Intel, Intel(R) Iris(R) Xe Graphics (0x000046A6) Direct3D11 vs_5_0 ps_5_0, D3D11)', 'extensions': ['ANGLE_instanced_arrays', 'EXT_blend_minmax', 'EXT_clip_control', 'EXT_color_buffer_half_float', 'EXT_depth_clamp', 'EXT_disjoint_timer_query', 'EXT_float_blend', 'EXT_frag_depth', 'EXT_polygon_offset_clamp', 'EXT_shader_texture_lod', 'EXT_texture_compression_bptc', 'EXT_texture_compression_rgtc', 'EXT_texture_filter_anisotropic', 'EXT_texture_mirror_clamp_to_edge', 'EXT_sRGB', 'KHR_parallel_shader_compile', 'OES_element_index_uint', 'OES_fbo_render_mipmap', 'OES_standard_derivatives', 'OES_texture_float', 'OES_texture_float_linear', 'OES_texture_half_float', 'OES_texture_half_float_linear', 'OES_vertex_array_object', 'WEBGL_blend_func_extended', 'WEBGL_color_buffer_float', 'WEBGL_compressed_texture_s3tc', 'WEBGL_compressed_texture_s3tc_srgb', 'WEBGL_debug_renderer_info', 'WEBGL_debug_shaders', 'WEBGL_depth_texture', 'WEBGL_draw_buffers', 'WEBGL_lose_context', 'WEBGL_multi_draw', 'WEBGL_polygon_mode']}]

def _waf_fingerprint(user_agent):
    ts = int(time.time() * 1000)
    gpu = random.choice(_GPUS)
    is_mobile = 'Mobile' in (user_agent or '') or 'Android' in (user_agent or '')
    bins = [random.randrange(0, 40) for _ in range(256)]
    bins[0], bins[-1] = (random.randrange(14473, 16573), random.randrange(14473, 16573))
    fp = {'metrics': {'fp2': 1, 'browser': 0, 'capabilities': 1, 'gpu': 7, 'dnt': 0, 'math': 0, 'screen': 0, 'navigator': 0, 'auto': 1, 'stealth': 0, 'subtle': 0, 'canvas': 5, 'formdetector': 1, 'be': 0}, 'start': ts, 'flashVersion': None, 'plugins': [{'name': 'PDF Viewer', 'str': 'PDF Viewer '}, {'name': 'Chrome PDF Viewer', 'str': 'Chrome PDF Viewer '}, {'name': 'Chromium PDF Viewer', 'str': 'Chromium PDF Viewer '}, {'name': 'Microsoft Edge PDF Viewer', 'str': 'Microsoft Edge PDF Viewer '}, {'name': 'WebKit built-in PDF', 'str': 'WebKit built-in PDF '}], 'dupedPlugins': 'PDF Viewer Chrome PDF Viewer Chromium PDF Viewer Microsoft Edge PDF Viewer WebKit built-in PDF ||' + ('360-780-780-24-*-*-*' if is_mobile else '1920-1080-1032-24-*-*-*'), 'screenInfo': '360-780-780-24-*-*-*' if is_mobile else '1920-1080-1032-24-*-*-*', 'referrer': '', 'userAgent': user_agent, 'location': '', 'webDriver': False, 'capabilities': {'css': {'textShadow': 1, 'WebkitTextStroke': 1, 'boxShadow': 1, 'borderRadius': 1, 'borderImage': 1, 'opacity': 1, 'transform': 1, 'transition': 1}, 'js': {'audio': True, 'geolocation': random.choice([True, False]), 'localStorage': 'supported', 'touch': is_mobile, 'video': True, 'webWorker': random.choice([True, False])}, 'elapsed': 1}, 'gpu': {'vendor': gpu['vendor'], 'model': gpu['model'], 'extensions': gpu['extensions']}, 'dnt': None, 'math': {'tan': '-1.4214488238747245', 'sin': '0.8178819121159085', 'cos': '-0.5753861119575491'}, 'automation': {'wd': {'properties': {'document': [], 'window': [], 'navigator': []}}, 'phantom': {'properties': {'window': []}}}, 'stealth': {'t1': 0, 't2': 0, 'i': 1, 'mte': 0, 'mtd': False}, 'crypto': {'crypto': 1, 'subtle': 1, 'encrypt': True, 'decrypt': True, 'wrapKey': True, 'unwrapKey': True, 'sign': True, 'verify': True, 'digest': True, 'deriveBits': True, 'deriveKey': True, 'getRandomValues': True, 'randomUUID': True}, 'canvas': {'hash': random.randrange(645172295, 735192295), 'emailHash': None, 'histogramBins': bins}, 'formDetected': False, 'numForms': 0, 'numFormElements': 0, 'be': {'si': False}, 'end': ts + random.randint(1, 5), 'errors': [], 'version': '2.4.0', 'id': str(__import__('uuid').uuid4())}
    payload = json.dumps(fp, separators=(',', ':'))
    checksum = _encode_number(_calculate_crc(payload))
    return (checksum, _aes_encrypt(('%s#%s' % (checksum, payload)).encode('utf-8')))

class _AwsWaf:

    def __init__(self, goku_props, endpoint, domain, user_agent=WAF_UA, proxy=None):
        try:
            from curl_cffi import requests as _requests
            self._cffi = True
        except ImportError:
            import requests as _requests
            self._cffi = False
        self.session = _requests.Session(impersonate='chrome') if self._cffi else _requests.Session()
        if isinstance(proxy, str) and proxy.strip():
            value = proxy.strip()
            if '://' not in value:
                value = 'http://' + value
            self.proxies = {'http': value, 'https': value}
        elif isinstance(proxy, dict):
            self.proxies = proxy
        else:
            self.proxies = None
        is_android = 'Android' in (user_agent or '')
        is_mobile = is_android or 'Mobile' in (user_agent or '')
        self.session.headers.update({'connection': 'keep-alive', 'sec-ch-ua-platform': '"Android"' if is_android else '"Windows"', 'user-agent': user_agent, 'sec-ch-ua': '"Not.A/Brand";v="99", "Chromium";v="136", "Android WebView";v="136"' if is_android else '"Chromium";v="136", "Google Chrome";v="136", "Not.A/Brand";v="99"', 'sec-ch-ua-mobile': '?1' if is_mobile else '?0', 'accept': '*/*', 'sec-fetch-site': 'cross-site', 'sec-fetch-mode': 'cors', 'sec-fetch-dest': 'empty', 'accept-encoding': 'gzip, deflate, br, zstd', 'accept-language': 'ja-JP,ja;q=0.9,en-US;q=0.8,en;q=0.7'})
        self.goku_props = goku_props
        self.user_agent = user_agent
        self.domain = domain
        self.endpoint = endpoint

    def _kwargs(self):
        kwargs = {'timeout': 15}
        if self.proxies:
            kwargs['proxies'] = self.proxies
        return kwargs

    def get_inputs(self):
        return self.session.get('https://%s/inputs?client=browser' % self.endpoint, **self._kwargs()).json()

    def build_payload(self, inputs):
        verify_func = _CHALLENGE_TYPES[inputs['challenge_type']]
        checksum, fingerprint = _waf_fingerprint(self.user_agent)
        is_mp = inputs['challenge_type'] == _MP_CHALLENGE
        if is_mp:
            solution_data = verify_func(inputs['challenge']['input'], checksum, inputs['difficulty'])
            solution_in_metadata = None
        else:
            solution_data = None
            solution_in_metadata = verify_func(inputs['challenge']['input'], checksum, inputs['difficulty'])
        payload = {'challenge': inputs['challenge'], 'checksum': checksum, 'solution': solution_in_metadata, 'signals': [{'name': 'Zoey', 'value': {'Present': fingerprint}}], 'existing_token': None, 'client': 'Browser', 'domain': self.domain, 'metrics': [{'name': '2', 'value': round(random.uniform(0.5, 3.0), 13), 'unit': '2'}, {'name': '100', 'value': 1, 'unit': '2'}, {'name': '101', 'value': 1, 'unit': '2'}, {'name': '102', 'value': 1, 'unit': '2'}, {'name': '103', 'value': random.randint(8, 12), 'unit': '2'}, {'name': '104', 'value': 0, 'unit': '2'}, {'name': '105', 'value': 0, 'unit': '2'}, {'name': '106', 'value': 0, 'unit': '2'}, {'name': '107', 'value': 0, 'unit': '2'}, {'name': '108', 'value': 1, 'unit': '2'}, {'name': 'undefined', 'value': 1, 'unit': '2'}, {'name': '110', 'value': 0, 'unit': '2'}, {'name': '111', 'value': random.randint(20, 35), 'unit': '2'}, {'name': '112', 'value': random.randint(1, 3), 'unit': '2'}, {'name': 'undefined', 'value': 1, 'unit': '2'}, {'name': '3', 'value': round(random.uniform(8.0, 16.0), 15), 'unit': '2'}, {'name': '7', 'value': 0, 'unit': '4'}, {'name': '1', 'value': round(random.uniform(50.0, 90.0), 1), 'unit': '2'}, {'name': '4', 'value': round(random.uniform(4.0, 8.0), 13), 'unit': '2'}, {'name': '5', 'value': round(random.uniform(0.3, 1.5), 13), 'unit': '2'}, {'name': '6', 'value': round(random.uniform(60.0, 90.0), 14), 'unit': '2'}, {'name': '8', 'value': 1, 'unit': '4'}], 'goku_props': self.goku_props}
        return (payload, solution_data, is_mp)

    def verify(self, payload, solution_data=None, is_mp=False):
        return self._mp_verify(payload, solution_data) if is_mp else self._legacy_verify(payload)

    def _mp_verify(self, payload, solution_data):
        self.session.headers.update({'origin': 'https://%s' % self.domain, 'referer': 'https://%s/' % self.domain})
        if 'content-type' in self.session.headers:
            del self.session.headers['content-type']
        metadata = json.dumps(payload, separators=(',', ':'))
        kwargs = self._kwargs()
        if self._cffi:
            from curl_cffi import CurlMime
            multipart = CurlMime()
            multipart.addpart(name='solution_data', content_type='text/plain', data=solution_data.encode('utf-8'))
            multipart.addpart(name='solution_metadata', content_type='application/json', data=metadata.encode('utf-8'))
            response = self.session.post('https://%s/mp_verify' % self.endpoint, multipart=multipart, **kwargs)
        else:
            files = [('solution_data', (None, solution_data.encode('utf-8'), 'text/plain')), ('solution_metadata', (None, metadata.encode('utf-8'), 'application/json'))]
            response = self.session.post('https://%s/mp_verify' % self.endpoint, files=files, **kwargs)
        result = response.json()
        if result.get('token'):
            return result['token']
        if result.get('inputs'):
            raise WafChallenge('mp_verify: トークン取得失敗、新しいチャレンジが返りました')
        raise WafChallenge('mp_verify: 予期しないレスポンス')

    def _legacy_verify(self, payload):
        self.session.headers.update({'content-type': 'text/plain;charset=UTF-8', 'origin': 'https://%s' % self.domain, 'referer': 'https://%s/' % self.domain})
        result = self.session.post('https://%s/verify' % self.endpoint, json=payload, **self._kwargs()).json()
        if not isinstance(result, dict) or not result.get('token'):
            raise WafChallenge('verify: トークンが返りませんでした')
        return result['token']

    def __call__(self, max_retries=3):
        last = None
        try:
            for attempt in range(max_retries):
                try:
                    inputs = self.get_inputs()
                    payload, solution_data, is_mp = self.build_payload(inputs)
                    return self.verify(payload, solution_data, is_mp)
                except Exception as exc:
                    last = exc
                    if attempt == max_retries - 1:
                        raise
        finally:
            try:
                self.session.close()
            except Exception:
                pass
        raise WafChallenge(str(last) if last else 'unknown error')

def _waf_is_challenge(response):
    if response.status != 202:
        return False
    action = (response.headers.get('x-amzn-waf-action') or '').lower()
    return action in {'challenge', 'captcha'}

def _waf_nav_headers(user_agent):
    return {'User-Agent': user_agent, 'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8', 'Accept-Language': 'ja-JP,ja;q=0.9,en-US;q=0.8', 'Sec-Fetch-Dest': 'document', 'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Site': 'none', 'Sec-Fetch-User': '?1', 'Upgrade-Insecure-Requests': '1', 'Cache-Control': 'no-cache'}

def _waf_parse(html):
    matches = re.search('window\\.gokuProps\\s*=\\s*({.*?});', html or '', re.DOTALL)
    if not matches:
        raise WafChallenge('gokuProps が見つかりません')
    endpoints = re.search('src=["\']https://([^"\']+)/challenge\\.js', html or '')
    if not endpoints:
        raise WafChallenge('challenge.js の endpoint が見つかりません')
    return (json.loads(matches.group(1)), endpoints.group(1))

def _waf_solve_sync(html, user_agent, proxy):
    goku_props, endpoint = _waf_parse(html)
    return _AwsWaf(goku_props=goku_props, endpoint=endpoint, domain='www.paypay.ne.jp', user_agent=user_agent, proxy=proxy)()

async def _waf_fetch_page(session, proxy, user_agent):
    try:
        page = await session.request('GET', _WAF_CHALLENGE_PAGE, headers=_waf_nav_headers(user_agent), proxy=proxy, allow_redirects=False)
        html = page.text
        if callable(html):
            html = html()
        if asyncio.iscoroutine(html):
            html = await html
        elif hasattr(html, '__await__'):
            html = await html
        status = page.status
    except Exception as exc:
        raise WafChallenge('チャレンジページ取得失敗: %s' % type(exc).__name__) from exc
    if 'gokuProps' not in html:
        raise WafChallenge('チャレンジページに gokuProps がありません (HTTP %s, %d bytes)' % (status, len(html)))
    return html

async def _waf_solve(session, response, *, proxy=None, user_agent=WAF_UA):
    try:
        html = response.text
        if callable(html):
            html = html()
        if asyncio.iscoroutine(html):
            html = await html
        elif hasattr(html, '__await__'):
            html = await html
    except Exception:
        html = ''
    if 'gokuProps' not in html:
        html = await _waf_fetch_page(session, proxy, user_agent)
    loop = asyncio.get_running_loop()
    try:
        token = await asyncio.wait_for(loop.run_in_executor(None, _waf_solve_sync, html, user_agent, proxy), timeout=45)
    except asyncio.TimeoutError as exc:
        raise WafChallenge('solve timeout') from exc
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise WafChallenge('solve failed: %s: %s' % (type(exc).__name__, str(exc)[:120])) from exc
    if not isinstance(token, str) or not token:
        raise WafChallenge('空のトークン')
    jar = getattr(session, 'cookie_jar', None)
    if jar is None:
        raise WafChallenge('cookie jar が見つかりません')
    jar.update_cookies({WAF_COOKIE: token}, response_url=__import__('yarl').URL(_WAF_ORIGIN))
    print('aws-waf-token acquired (%d chars)' % len(token), flush=True)
    return token
BASE_URL = 'https://www.paypay.ne.jp'
TOKEN_URL = f'{BASE_URL}/app/v1/oauth/token'
LOOKUP_URL = f'{BASE_URL}/app/v2/p2p-api/getP2PLinkInfo'
ACCEPT_URL = f'{BASE_URL}/app/v2/p2p-api/acceptP2PSendMoneyLink'
RELEASE_URL = f'{BASE_URL}/app/v2/p2p-api/cancelP2PSendMoneyLink'
HISTORY_URL = f'{BASE_URL}/app/v2/bff/getPay2BalanceHistory'
_ACCOUNT_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'paypay_data.json')

def _code(cd):
    if not isinstance(cd, str):
        return None
    cd = cd.strip()
    if 'https://' in cd:
        cd = cd.replace('https://pay.paypay.ne.jp/', '')
    cd = cd.strip('/')
    if re.fullmatch('[A-Za-z0-9]+', cd or ''):
        return cd
    return None

async def _json_dict(response):
    data = response.json()
    if asyncio.iscoroutine(data):
        data = await data
    elif hasattr(data, '__await__'):
        data = await data
    return data if isinstance(data, dict) else {}

def _success(result):
    return isinstance(result, dict) and isinstance(result.get('header'), dict) and (result['header'].get('resultCode') == 'S0000')

def _password_payload(phone, password, client_uuid):
    return {'scope': 'SIGN_IN', 'client_uuid': f'{client_uuid}', 'grant_type': 'password', 'username': phone, 'password': password, 'add_otp_prefix': True, 'language': 'ja'}

def _login_headers(referer=None):
    return {'User-Agent': ua.set(), 'Accept': 'application/json, text/plain, */*', 'Content-Type': 'application/json', 'Origin': BASE_URL, 'Referer': referer or f'{BASE_URL}/app/account/sign-in'}

def _link_headers(token, code):
    return {'Accept': 'application/json, text/plain, */*', 'User-Agent': WAF_UA, 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token, 'Referer': f'https://pay.paypay.ne.jp/{code}'}

async def _request(session, method, url, headers, proxy=None, **kwargs):
    proxy = proxy or (load_proxy() or None)
    kwargs.setdefault('allow_redirects', False)
    response = await session.request(method, url, headers=headers, proxy=proxy, timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT), **kwargs)
    if not _waf_is_challenge(response):
        return response
    waf_headers = dict(headers)
    waf_headers['User-Agent'] = WAF_UA
    try:
        await _waf_solve(session, response, proxy=proxy, user_agent=headers.get('User-Agent') or WAF_UA)
    except Exception as error:
        print('WAF_SOLVE_EXC: %s: %s' % (type(error).__name__, error), flush=True)
        return response
    response = await session.request(method, url, headers=waf_headers, proxy=proxy, timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT), **kwargs)
    if _waf_is_challenge(response):
        print('WAF_CHALLENGE_CONTINUES: HTTP %s' % response.status, flush=True)
    return response

async def _login_token(session, phone, password, client_uuid, referer=None, proxy=None):
    response = await _request(session, 'POST', TOKEN_URL, _login_headers(referer), json=_password_payload(phone, password, client_uuid), proxy=proxy)
    if response.status >= 400:
        return None
    data = await _json_dict(response)
    token = data.get('access_token')
    if isinstance(token, str) and token and (data.get('response_type') != 'ErrorResponse'):
        return token
    return None

async def _lookup_link(session, code, token, client_uuid, proxy=None):
    response = await _request(session, 'GET', LOOKUP_URL, _link_headers(token, code), params={'verificationCode': code, 'client_uuid': f'{client_uuid}'}, proxy=proxy)
    if response.status >= 400:
        print(f'LOOKUP_HTTP: {response.status}', flush=True)
        return False
    info = await _json_dict(response)
    if not _success(info):
        return False
    payload = info.get('payload')
    if not isinstance(payload, dict) or payload.get('orderStatus') != 'PENDING':
        return False
    return info

def _is_locked(info):
    payload = info.get('payload') or {}
    pending = payload.get('pendingP2PInfo') or {}
    return bool(isinstance(pending, dict) and pending.get('isSetPasscode'))

async def login(phoneNumber: str, password: str, uuid: str):
    try:
        async with aiohttp.ClientSession() as session:
            response = await _request(session, 'POST', TOKEN_URL, _login_headers(), json=_password_payload(phoneNumber, password, uuid))
            return await _json_dict(response)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, WafChallenge) as error:
        print(f'LOGIN_REQ_EXC: {type(error).__name__}: {error}', flush=True)
        return {'response_type': 'ErrorResponse'}

async def login_otp(set_uuid, otp, otpid, otp_pre):
    payload = {'scope': 'SIGN_IN', 'client_uuid': f'{set_uuid}', 'grant_type': 'otp', 'otp_prefix': str(otp_pre), 'otp': otp, 'otp_reference_id': otpid, 'username_type': 'MOBILE', 'language': 'ja'}
    try:
        async with aiohttp.ClientSession() as session:
            response = await _request(session, 'POST', TOKEN_URL, _login_headers(), json=payload)
            data = await _json_dict(response)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, WafChallenge) as error:
        print(f'OTP_REQ_EXC: {type(error).__name__}: {error}', flush=True)
        return None
    if data.get('response_type') == 'ErrorResponse':
        return 'ERR'
    if data.get('access_token'):
        return 'OK'
    return None

def _stored_credentials():
    try:
        with open(_ACCOUNT_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as error:
        print(f'PAYPAY_ACCOUNT_EXC: {type(error).__name__}', flush=True)
        return None
    if not isinstance(data, dict):
        return None
    for entry in data.values():
        if isinstance(entry, dict) and all((isinstance(entry.get(k), str) and entry.get(k) for k in ('phone', 'password', 'uuid'))):
            return entry
    return None

async def check_link(cd):
    code = _code(cd)
    if code is None:
        return False
    credentials = _stored_credentials()
    if not credentials:
        print('PAYPAY_CHECK_LINK_CREDENTIALS_REQUIRED', flush=True)
        return False
    try:
        async with aiohttp.ClientSession() as session:
            token = await _login_token(session, credentials['phone'], credentials['password'], credentials['uuid'], f'https://pay.paypay.ne.jp/{code}')
            if not token:
                return False
            return await _lookup_link(session, code, token, credentials['uuid']) or False
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, WafChallenge) as error:
        print(f'API_REQ_EXC: {type(error).__name__}: {error}', flush=True)
        return False

def _request_body(code, payload, client_uuid, request_at, request_id):
    message = payload['message']
    return {'verificationCode': code, 'client_uuid': client_uuid, 'requestAt': request_at, 'requestId': message['data']['requestId'], 'orderId': message['data']['orderId'], 'senderMessageId': message['messageId'], 'senderChannelUrl': message['chatRoomId'], 'iosMinimumVersion': '3.45.0', 'androidMinimumVersion': '3.45.0'}

def _request_at():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime('%Y-%m-%dT%H:%M:%S+0900')

async def link_rev(cd: str, phoneNumber: str, password: str, uuid: str, link_password: str=None):
    code = _code(cd)
    if code is None:
        return False
    try:
        async with aiohttp.ClientSession() as session:
            token = await _login_token(session, phoneNumber, password, uuid, f'https://pay.paypay.ne.jp/{code}')
            if not token:
                return 'LOGINERR'
            link_info = await _lookup_link(session, code, token, uuid)
            if not link_info:
                return False
            if _is_locked(link_info) and link_password is None:
                return False
            body = _request_body(code, link_info['payload'], uuid, _request_at(), uuid_module.uuid4())
            if link_password:
                body['passcode'] = link_password
            response = await _request(session, 'POST', ACCEPT_URL, _link_headers(token, code), json=body)
            if response.status >= 400:
                print(f'REVERR: HTTP {response.status}', flush=True)
                return False
            return _success(await _json_dict(response))
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, WafChallenge) as error:
        print(f'REVERR: {type(error).__name__}: {error}', flush=True)
        return False

async def link_release_hold(cd: str, phoneNumber: str, password: str, uuid: str):
    code = _code(cd)
    if code is None:
        return False
    try:
        async with aiohttp.ClientSession() as session:
            token = await _login_token(session, phoneNumber, password, uuid, f'https://pay.paypay.ne.jp/{code}')
            if not token:
                return 'LOGINERR'
            response = await _request(session, 'GET', LOOKUP_URL, _link_headers(token, code), params={'verificationCode': code, 'client_uuid': f'{uuid}'})
            if response.status >= 400:
                print(f'LINK_REQ_EXC (Release): HTTP {response.status}', flush=True)
                return False
            link_info = await _json_dict(response)
            if not _success(link_info):
                return False
            payload = link_info.get('payload')
            if not isinstance(payload, dict) or payload.get('orderStatus') not in ('RESERVED', 'PENDING'):
                return False
            body = _request_body(code, payload, uuid, _request_at(), uuid_module.uuid4())
            response = await _request(session, 'POST', RELEASE_URL, _link_headers(token, code), json=body)
            if response.status >= 400:
                print(f'RELEASE_ERR: HTTP {response.status}', flush=True)
                return False
            return _success(await _json_dict(response))
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, WafChallenge) as error:
        print(f'RELEASE_ERR: {type(error).__name__}: {error}', flush=True)
        return False

class PayPayAsync:

    def __init__(self, phone: str=None, password: str=None, uuid: str=None):
        self.phone = phone
        self.password = password
        self.uuid = uuid
        self.session = None
        self.access_token = None
        self.proxy = load_proxy()

    async def __aenter__(self):
        self.session = aiohttp.ClientSession()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self.session:
            await self.session.close()
            self.session = None

    async def login(self):
        response = await _request(self.session, 'POST', TOKEN_URL, _login_headers(), json=_password_payload(self.phone, self.password, self.uuid), proxy=self.proxy or None)
        data = await _json_dict(response)
        self.access_token = data.get('access_token')
        return data

    async def check_link(self, cd):
        code = _code(cd)
        if code is None:
            return False
        client_uuid = self.uuid or uuid_module.uuid4()
        token = self.access_token
        if not token:
            token = await _login_token(self.session, self.phone, self.password, client_uuid, proxy=self.proxy or None)
            self.uuid = self.uuid or str(client_uuid)
            self.access_token = token
        if not token:
            print('401 Unauthorized - セッションが無効です。再ログインしてください。', flush=True)
            return False
        return await _lookup_link(self.session, code, token, client_uuid, proxy=self.proxy or None) or False

    async def get_history(self):
        if not self.access_token:
            raise Exception('先にログインしてください')
        headers = {'Authorization': f'Bearer {self.access_token}', 'User-Agent': ua.set(), 'Content-Type': 'application/json'}
        response = await _request(self.session, 'GET', HISTORY_URL, headers, proxy=self.proxy or None)
        return await _json_dict(response)
