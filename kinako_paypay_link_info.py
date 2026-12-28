from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping

class LinkInfoError(ValueError):
    pass

class ReceiveHoldError(LinkInfoError):
    pass

def check_accept_response(response: Mapping[str, Any]) -> str:
    root = _object(response, '受取レスポンス')
    header = _object(root.get('header'), 'header')
    error = root.get('error')
    if isinstance(error, Mapping):
        display = error.get('displayErrorResponse')
        codes = [error.get('backendResultCode')]
        if isinstance(display, Mapping):
            codes.append(display.get('backendResultCode'))
        if '42007013' in codes:
            raise ReceiveHoldError('受け取り一時保留です。相手側の確認後に再照会してください')
    if header.get('resultCode') != 'S0000' or error is not None:
        raise LinkInfoError('受取結果を確認できません。照合が必要です')
    return 'ACCEPT_ACKNOWLEDGED'

@dataclass(frozen=True)
class PayPayLinkInfo:
    order_id: str
    amount: int
    money_amount: int
    money_lite_amount: int
    sender_id: str
    sender_name: str
    sender_verified: bool | None
    requires_passcode: bool
    status: str

    @property
    def balance_type(self) -> str:
        if self.money_amount and self.money_lite_amount:
            return 'mixed'
        return 'money' if self.money_amount else 'money_lite'

    def exchange_jpy(self, money_rate: str, money_lite_rate: str) -> Decimal:
        try:
            rates = (Decimal(money_rate), Decimal(money_lite_rate))
        except (ValueError, ArithmeticError, TypeError) as exc:
            raise LinkInfoError('換金率が不正です') from exc
        if any((not r.is_finite() or not Decimal(0) <= r <= Decimal(1) for r in rates)):
            raise LinkInfoError('換金率は0〜1で指定してください')
        return self.money_amount * rates[0] + self.money_lite_amount * rates[1]

def _object(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise LinkInfoError(f'{name}がありません、または形式が不正です')
    return value

def _yen(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise LinkInfoError(f'{name}は0以上の整数である必要があります')
    return value

def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LinkInfoError(f'{name}がありません')
    return value

def parse_link_info(response: Mapping[str, Any]) -> PayPayLinkInfo:
    root = _object(response, 'レスポンス')
    header = _object(root.get('header'), 'header')
    if header.get('resultCode') != 'S0000' or root.get('error') is not None:
        raise LinkInfoError('PayPayのリンク照会に失敗しました')
    payload = _object(root.get('payload'), 'payload')
    if payload.get('orderStatus') != 'PENDING':
        raise LinkInfoError('受取待ちのリンクではありません')
    pending = _object(payload.get('pendingP2PInfo'), 'pendingP2PInfo')
    blocked = pending.get('isLinkBlocked')
    data_blocked = data_value = None
    raw_message = payload.get('message')
    if isinstance(raw_message, Mapping):
        data_value = raw_message.get('data')
    if isinstance(data_value, Mapping):
        data_blocked = data_value.get('isLinkBlocked')
    if blocked is True or data_blocked is True:
        raise ReceiveHoldError('リンクは受け取り保留・ブロック状態です')
    if blocked is not False or (data_blocked is not None and type(data_blocked) is not bool):
        raise LinkInfoError('リンクのブロック状態が不明です')
    passcode = pending.get('isSetPasscode')
    if type(passcode) is not bool:
        raise LinkInfoError('パスコード設定の状態が不明です')
    message = _object(payload.get('message'), 'message')
    data = _object(message.get('data'), 'message.data')
    if data.get('status') != 'PENDING':
        raise LinkInfoError('リンクの状態が一致しません')
    order_id = _text(pending.get('orderId'), '注文ID')
    if data.get('orderId') != order_id:
        raise LinkInfoError('注文IDが一致しません')
    amount = _yen(pending.get('amount'), '合計金額')
    if amount == 0 or _yen(data.get('amount'), '明細金額') != amount:
        raise LinkInfoError('金額が0円、または明細金額と一致しません')
    split = _object(data.get('subWalletSplit'), '残高内訳')
    money = _yen(split.get('senderEmoneyAmount'), 'マネー金額')
    lite = _yen(split.get('senderPrepaidAmount'), 'マネーライト金額')
    if money + lite != amount:
        raise LinkInfoError('残高内訳と合計金額が一致しません')
    sender = _object(payload.get('sender'), '送金者')
    sender_id = _text(sender.get('externalId'), '送金者ID')
    name = sender.get('displayName')
    if not isinstance(name, str):
        raise LinkInfoError('送金者名の形式が不正です')
    verified = sender.get('isEkycVerified')
    if verified is not None and type(verified) is not bool:
        raise LinkInfoError('本人確認フラグの形式が不正です')
    return PayPayLinkInfo(order_id, amount, money, lite, sender_id, name, verified, passcode, 'PENDING')

def recheck_after_hold(response: Mapping[str, Any], expected: PayPayLinkInfo) -> PayPayLinkInfo:
    current = parse_link_info(response)
    fields = ('order_id', 'amount', 'money_amount', 'money_lite_amount', 'sender_id')
    if any((getattr(current, field) != getattr(expected, field) for field in fields)):
        raise LinkInfoError('保留前の取引と一致しません。手動確認が必要です')
    return current
