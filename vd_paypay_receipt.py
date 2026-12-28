import asyncio
import copy
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from kinako_paypay_link_info import LinkInfoError, ReceiveHoldError, check_accept_response, parse_link_info, recheck_after_hold

def build_accept_payload(code, lookup, client_uuid, passcode=None):
    message = lookup['payload']['message']
    body = {'requestAt': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'orderId': message['data']['orderId'], 'verificationCode': code, 'requestId': str(uuid.uuid4()), 'senderMessageId': message['messageId'], 'senderChannelUrl': message['chatRoomId'], 'iosMinimumVersion': '3.45.0', 'androidMinimumVersion': '3.45.0', 'client_uuid': client_uuid}
    if passcode:
        body['passcode'] = passcode
    return body

class UnsupportedReceiptState(LinkInfoError):

    def __init__(self, order_status, message_status):

        def safe(value):
            if value is None:
                return 'MISSING'
            return value if isinstance(value, str) and re.fullmatch('[A-Z0-9_-]{1,40}', value) else 'INVALID'
        self.states = {'order_status': safe(order_status), 'message_status': safe(message_status)}
        super().__init__(f"PayPayの受取状態を判定できません。状態: {self.states['order_status']} / 明細: {self.states['message_status']}。取引は保持しています。追加送金せず、この状態名を管理者に伝えてください。")

class AuthenticatedPayPay:

    def __init__(self, session, account_external_id, client_uuid):
        if not account_external_id or not client_uuid:
            raise ValueError('認証済みアカウントIDとclient_uuidが必要です')
        self.session = session
        self.account_external_id = account_external_id
        self.client_uuid = client_uuid

    async def lookup(self, code):
        async with self.session.get('https://www.paypay.ne.jp/app/v2/p2p-api/getP2PLinkInfo', params={'verificationCode': code, 'client_uuid': self.client_uuid}, headers={'Cache-Control': 'no-cache'}, allow_redirects=False, timeout=20) as response:
            response.raise_for_status()
            if response.status != 200:
                raise LinkInfoError('認証済み照会に失敗しました')
            return await response.json()

    async def accept(self, code, lookup, passcode=None):
        body = build_accept_payload(code, lookup, self.client_uuid, passcode)
        async with self.session.post('https://www.paypay.ne.jp/app/v2/p2p-api/acceptP2PSendMoneyLink', json=body, allow_redirects=False, timeout=20) as response:
            response.raise_for_status()
            if response.status != 200:
                raise LinkInfoError('受取結果が不明です')
            return await response.json()

def inspect_receipt(response, expected, receiver_id):
    if response.get('header', {}).get('resultCode') != 'S0000' or response.get('error') is not None:
        raise LinkInfoError('認証済み照会に失敗しました')
    payload = response.get('payload', {})
    state = payload.get('orderStatus')
    if state == 'SUCCESS':
        state = 'COMPLETED'
    if state == 'PENDING':
        recheck_after_hold(response, expected)
        return 'PENDING'
    if state not in ('COMPLETED', 'CANCELLED'):
        raise UnsupportedReceiptState(state, payload.get('message', {}).get('data', {}).get('status'))
    pending = payload.get('pendingP2PInfo', {})
    data = payload.get('message', {}).get('data', {})
    split = data.get('subWalletSplit', {})
    amounts = (pending.get('amount'), data.get('amount'), split.get('senderEmoneyAmount'), split.get('senderPrepaidAmount'))
    if any((type(value) is not int or value < 0 for value in amounts)) or data.get('amount') != expected.amount:
        raise LinkInfoError('受取金額の形式または明細金額が一致しません')
    actual = (pending.get('orderId'), pending.get('amount'), split.get('senderEmoneyAmount'), split.get('senderPrepaidAmount'), payload.get('sender', {}).get('externalId'))
    wanted = (expected.order_id, expected.amount, expected.money_amount, expected.money_lite_amount, expected.sender_id)
    if actual != wanted or data.get('orderId') != expected.order_id or data.get('status') != state:
        raise LinkInfoError('取引情報が一致しません')
    if state == 'COMPLETED':
        receiver = payload.get('receiver') or data.get('receiver') or {}
        if receiver.get('externalId') != receiver_id:
            raise LinkInfoError('設置者の受取を確認できません')
    return state
