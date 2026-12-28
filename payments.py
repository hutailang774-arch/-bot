import asyncio
import copy
import re
import time
from dataclasses import asdict
import aiohttp
import paypayu
from kinako_paypay_link_info import LinkInfoError, PayPayLinkInfo, ReceiveHoldError, parse_link_info, check_accept_response
from vd_paypay_receipt import AuthenticatedPayPay, inspect_receipt
_original_load_proxy = paypayu.load_proxy

def extract_link(text):
    found = re.findall('https://pay\\.paypay\\.ne\\.jp/([A-Za-z0-9]{8,64})(?![A-Za-z0-9])', text)
    if len(set(found)) != 1:
        raise LinkInfoError('PayPay送金リンクを1つ入力してください。')
    return found[0]

class Payments:

    def __init__(self, store):
        self.store = store
        self.lock = asyncio.Lock()
        paypayu.load_proxy = self.load_proxy

    def load_proxy(self):
        settings = self.store.read('settings.json')
        if 'paypay_proxy' in settings:
            return settings['paypay_proxy'] or None
        return _original_load_proxy()

    async def confirm(self, order):
        async with self.lock:
            account = self.store.read('accounts.json').get(str(order['seller']))
            if not account:
                raise LinkInfoError('販売者のPayPay口座が未登録です。')
            journal = self.store.read('receipts.json')
            code = order['link_code']
            row = journal.get(code)
            if row and row['owner'] != order['id']:
                raise LinkInfoError('このリンクは別の注文に使用されています。')
            proxy = paypayu.load_proxy()
            async with aiohttp.ClientSession(proxy=proxy, timeout=aiohttp.ClientTimeout(total=25)) as session:
                client = paypayu.PayPayAsync(account['phone'], account['password'], account['uuid'])
                client.session = session
                result = await client.login()
                if not isinstance(result, dict) or not result.get('access_token'):
                    return 'auth_required'
                session.headers.update(Authorization='Bearer ' + result['access_token'], **{'User-Agent': paypayu.ua.set(), 'Accept': 'application/json', 'Content-Type': 'application/json', 'Origin': 'https://www.paypay.ne.jp', 'Referer': 'https://www.paypay.ne.jp/app/account/sign-in'})
                async with session.get('https://www.paypay.ne.jp/app/v2/users/self', allow_redirects=False) as response:
                    response.raise_for_status()
                    profile = await response.json()
                receiver = profile.get('data', {}).get('external_id')
                if profile.get('result_info', {}).get('result_status') != 'S' or not receiver:
                    raise LinkInfoError('受取口座を確認できません。')
                if row and row['receiver'] != receiver:
                    raise LinkInfoError('受取口座が注文時と異なります。')
                api = AuthenticatedPayPay(session, receiver, account['uuid'])
                raw = await api.lookup(code)
                if row is None:
                    original = copy.deepcopy(raw)
                    payload = original.get('payload', {})
                    for part in (payload.get('pendingP2PInfo', {}), payload.get('message', {}).get('data', {})):
                        if part.get('isLinkBlocked') is True:
                            part['isLinkBlocked'] = False
                    expected = parse_link_info(original)
                    if expected.requires_passcode or expected.amount != order['total']:
                        raise LinkInfoError(f"パスコードなし・合計{order['total']:,}円のリンクを入力してください。")
                    if any((r['expected']['order_id'] == expected.order_id for r in journal.values())):
                        raise LinkInfoError('この送金は別の注文に使用されています。')
                    if payload.get('orderStatus') != 'PENDING':
                        raise LinkInfoError('未使用の送金リンクを入力してください。')
                    row = journal[code] = dict(owner=order['id'], receiver=receiver, expected=asdict(expected), last_accept=0)
                    self.store.save('receipts.json', journal)
                expected = PayPayLinkInfo(**row['expected'])
                held = False
                try:
                    state = inspect_receipt(raw, expected, receiver)
                except ReceiveHoldError:
                    state, held = ('HELD', True)
                if state == 'PENDING' and time.time() - row['last_accept'] >= 60:
                    row['last_accept'] = time.time()
                    self.store.save('receipts.json', journal)
                    try:
                        check_accept_response(await api.accept(code, raw))
                    except ReceiveHoldError:
                        held = True
                    except (aiohttp.ClientError, asyncio.TimeoutError, LinkInfoError, ValueError, KeyError):
                        pass
                if state in ('COMPLETED', 'CANCELLED'):
                    return state.lower()
                for delay in (0, 1, 2, 3):
                    await asyncio.sleep(delay)
                    try:
                        state = inspect_receipt(await api.lookup(code), expected, receiver)
                        if state in ('COMPLETED', 'CANCELLED'):
                            return state.lower()
                    except ReceiveHoldError:
                        held = True
                    except (aiohttp.ClientError, asyncio.TimeoutError, LinkInfoError, ValueError, KeyError):
                        continue
                return 'held' if held else 'unknown'
