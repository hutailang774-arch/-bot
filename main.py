import asyncio
import base64
import io
import json
import logging
import os
import re
import uuid
from pathlib import Path
import aiohttp
import discord
from discord import app_commands, ui
from discord.ext import commands, tasks
from dotenv import load_dotenv
from catalog import load_catalog
from service import Service
from storage import Storage
from ui import PublicPanel, OrderView, catalog_embeds, order_embed, reply
import paypayu
ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
store = Storage(ROOT / 'data')

def allowed(user_id):
    path = ROOT / 'config.json'
    config = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    try:
        owner = int(config.get('owner_id') or os.environ.get('OWNER_ID', ''))
    except ValueError:
        return False
    if user_id == owner:
        return True
    return str(user_id) in {str(i) for i in config.get('allowed_user_ids', [])}

async def seller(it):
    if it.guild_id and allowed(it.user.id):
        return True
    await reply(it, '販売者権限が必要です。')
    return False

class OTPModal(ui.Modal, title='PayPay SMS認証'):
    code = ui.TextInput(label='SMS認証コード', min_length=4, max_length=12)

    def __init__(self, challenge):
        super().__init__(timeout=300)
        self.challenge = challenge

    async def on_submit(self, it):
        view = self.challenge
        if not view.valid(it):
            return await reply(it, '認証が期限切れか、権限がありません。')
        code = self.code.value.strip()
        if not re.fullmatch('[0-9]{4,12}', code):
            return await reply(it, 'SMSの数字を入力してください。')
        await it.response.defer(ephemeral=True)
        async with view.lock:
            if not view.valid(it):
                return await reply(it, '認証を開始し直してください。')
            payload = dict(scope='SIGN_IN', client_uuid=view.device, grant_type='otp', otp_prefix=view.result.get('otp_prefix', ''), otp=code, otp_reference_id=view.result['otp_reference_id'], username_type='MOBILE', language='ja')
            try:
                async with view.client.session.post('https://www.paypay.ne.jp/app/v1/oauth/token', json=payload, headers={'User-Agent': paypayu.ua.set()}, allow_redirects=False) as response:
                    data = await response.json()
                    if response.status != 200 or not isinstance(data, dict) or (not data.get('access_token')):
                        return await reply(it, 'SMS認証を完了できませんでした。新しく届いたコードを確認してください。')
                save_account(it.user.id, view.phone, view.password, view.device)
                view.stop()
                await view.client.session.close()
            except aiohttp.ClientError:
                return await reply(it, 'PayPayと通信できません。時間をおいてお試しください。')
        await reply(it, 'PayPay受取口座を登録しました。')

def save_account(user_id, phone, password, device):
    store.update('accounts.json', lambda data: data.update({str(user_id): dict(phone=phone, password=password, uuid=device)}))

class OTPView(ui.View):

    def __init__(self, user_id, phone, password, device, client, result):
        super().__init__(timeout=300)
        self.user_id, self.phone, self.password, self.device = (user_id, phone, password, device)
        self.client, self.result, self.lock = (client, result, asyncio.Lock())

    def valid(self, it):
        return not self.is_finished() and it.user.id == self.user_id and allowed(it.user.id)

    @ui.button(label='SMS認証コードを入力', style=discord.ButtonStyle.primary)
    async def enter(self, it, button):
        if not self.valid(it):
            return await reply(it, '認証が期限切れか、権限がありません。')
        await it.response.send_modal(OTPModal(self))

    async def on_timeout(self):
        await self.client.session.close()
        self.password = ''

class LoginModal(ui.Modal, title='PayPay受取口座の登録'):
    phone = ui.TextInput(label='電話番号', max_length=24)
    password = ui.TextInput(label='パスワード', max_length=200)

    async def on_submit(self, it):
        if not await seller(it):
            return
        await it.response.defer(ephemeral=True)
        device = str(uuid.uuid4())
        client = paypayu.PayPayAsync(self.phone.value.strip(), self.password.value, device)
        client.session = aiohttp.ClientSession(proxy=paypayu.load_proxy(), timeout=aiohttp.ClientTimeout(total=25))
        keep = False
        try:
            result = await client.login()
            if result.get('access_token'):
                save_account(it.user.id, client.phone, client.password, device)
                await reply(it, 'PayPay受取口座を登録しました。')
            elif result.get('otp_reference_id'):
                view = OTPView(it.user.id, client.phone, client.password, device, client, result)
                await reply(it, 'SMS認証コードを入力してください。', view=view)
                keep = True
            else:
                await reply(it, 'PayPayにログインできませんでした。入力情報と通信状況を確認してください。')
        except (aiohttp.ClientError, ValueError, AttributeError):
            await reply(it, 'PayPayとの通信を完了できませんでした。')
        finally:
            if not keep:
                await client.session.close()
nyanko = app_commands.Group(name='にゃんこ', description='にゃんこ代行を利用します', guild_only=True)
admin = app_commands.Group(name='にゃんこ管理', description='にゃんこ代行を管理します', guild_only=True)

@nyanko.command(name='パネル', description='代行メニューのパネルを設置します')
async def place(it: discord.Interaction):
    if not await seller(it):
        return
    if not isinstance(it.channel, discord.TextChannel):
        return await reply(it, 'テキストチャンネルで実行してください。')
    await it.response.defer(ephemeral=True)
    service = it.client.service
    message = await it.channel.send(embeds=catalog_embeds(service, it.user.id), view=PublicPanel(service), allowed_mentions=discord.AllowedMentions.none())
    try:
        store.update('panels.json', lambda data: data.update({str(message.id): dict(seller=it.user.id, guild=it.guild_id, channel=it.channel.id)}))
    except OSError:
        await message.delete()
        raise
    await reply(it, '代行パネルを設置しました。')

@nyanko.command(name='paypay登録', description='受取PayPay口座を登録します')
async def register(it: discord.Interaction):
    if await seller(it):
        await it.response.send_modal(LoginModal())

async def item_choices(it, current):
    return [app_commands.Choice(name=row['name'], value=item_id) for item_id, row in it.client.service.catalog.items() if current.casefold() in row['name'].casefold()][:25]

@nyanko.command(name='価格', description='自分の代行メニューの価格を設定します')
@app_commands.autocomplete(item=item_choices)
@app_commands.describe(item='価格を変更するメニュー', price='設定する価格')
async def price(it: discord.Interaction, item: str, price: app_commands.Range[int, 0, 1000000]):
    if not await seller(it):
        return
    if item not in it.client.service.catalog:
        return await reply(it, '一覧からメニューを選択してください。')
    store.update('prices.json', lambda data: data.setdefault(str(it.user.id), {}).update({item: price}))
    await it.response.defer(ephemeral=True)
    for message_id, config in store.read('panels.json').items():
        if config['seller'] != it.user.id:
            continue
        try:
            channel = it.client.get_channel(config['channel']) or await it.client.fetch_channel(config['channel'])
            message = await channel.fetch_message(int(message_id))
            await message.edit(embeds=catalog_embeds(it.client.service, it.user.id), view=PublicPanel(it.client.service))
        except discord.HTTPException:
            continue
    await reply(it, f'価格を{price:,}円に設定しました。')

@nyanko.command(name='注文', description='自分の注文を確認します')
async def history(it: discord.Interaction, order_id: str=''):
    rows = [row for row in store.read('orders.json').values() if row['buyer'] == it.user.id]
    if order_id:
        row = next((r for r in rows if r['id'] == order_id), None)
        if not row:
            return await reply(it, '注文が見つかりません。')
        return await reply(it, embed=order_embed(row), view=OrderView(it.client.service, row['id']))
    await reply(it, '\n'.join((f"`{row['id']}` {row['total']:,}円 {order_embed(row).description.splitlines()[0]}" for row in rows[-10:][::-1])) or '注文はありません。')

@nyanko.command(name='取消', description='受取処理を開始していない注文を取り消します')
async def cancel(it: discord.Interaction, order_id: str):
    await it.response.defer(ephemeral=True)
    async with it.client.service.locks.setdefault(order_id, asyncio.Lock()):
        row = store.read('orders.json').get(order_id)
        if not row or row['buyer'] != it.user.id:
            return await reply(it, '自分の注文番号を指定してください。')
        receipt = store.read('receipts.json').get(row['link_code'], {})
        if row['state'] not in {'pending', 'auth_required'} or receipt.get('last_accept'):
            return await reply(it, '受取確認中・入金済みの注文は取り消せません。再送金せず状況を確認してください。')
        store.order(order_id, state='cancelled')
    await reply(it, '受取処理前の注文を取り消しました。送金リンクはPayPayアプリでご確認ください。')

@nyanko.command(name='バックアップ', description='登録したセーブのバックアップを取得します')
async def backup(it: discord.Interaction, order_id: str):
    row = store.read('orders.json').get(order_id)
    if not row or row['buyer'] != it.user.id or (not any((r['operation'] == 'backup' for r in row['items']))) or (not row.get('prepared')):
        return await reply(it, 'バックアップ登録済みの自分の注文を指定してください。')
    files = [discord.File(io.BytesIO(base64.b64decode(row['original'])), filename='before-SAVE_DATA'), discord.File(io.BytesIO(base64.b64decode(row['prepared'])), filename='after-SAVE_DATA')]
    await reply(it, 'BCSFEで読み込める編集前・編集後のセーブです。', files=files)

@nyanko.command(name='実績設定', description='代行完了時の自動実績の投稿先を設定します')
@app_commands.describe(channel='実績を自動投稿するチャンネル', enabled='自動投稿を有効にするか')
async def configure_vouch(it: discord.Interaction, channel: discord.TextChannel=None, enabled: bool=True):
    if not await seller(it):
        return
    key = f'{it.guild_id}:{it.user.id}'
    current = store.read('auto_vouch.json').get(key)
    if enabled:
        if not channel or channel.guild.id != it.guild_id:
            return await reply(it, '同じサーバーの投稿先チャンネルを指定してください。')
        permissions = channel.permissions_for(it.guild.me)
        if not all((permissions.view_channel, permissions.send_messages, permissions.embed_links, permissions.read_message_history)):
            return await reply(it, '投稿先でBotの閲覧・送信・埋め込みリンク・メッセージ履歴の閲覧を許可してください。')
    import time
    config = dict(enabled=enabled, channel=channel.id if channel else (current or {}).get('channel'), since=current['since'] if current and current.get('enabled') and enabled else time.time())
    store.update('auto_vouch.json', lambda data: data.update({key: config}))
    await reply(it, '今後の代行完了時に実績を自動投稿します。' if enabled else '自動実績投稿を停止しました。')

@admin.command(name='プロキシ', description='PayPay用の共通プロキシを設定します')
async def proxy(it: discord.Interaction, url: str=''):
    if it.user.id != it.client.owner_id:
        return await reply(it, 'オーナー権限が必要です。')
    if url and (not re.fullmatch('https?://[^\\s]+', url)):
        return await reply(it, 'HTTP形式のプロキシを指定してください。')
    store.update('settings.json', lambda data: data.update(paypay_proxy=url.strip()))
    await reply(it, 'PayPay用プロキシを設定しました。' if url else 'プロキシ設定を解除しました。')

@admin.command(name='再開', description='入金確認済みの処理を再開します')
async def resume(it: discord.Interaction, order_id: str):
    if it.user.id != it.client.owner_id:
        return await reply(it, 'オーナー権限が必要です。')
    row = store.read('orders.json').get(order_id)
    if not row or row['state'] != 'review' or row.get('resume_state') not in {'paid', 'downloaded', 'prepared'}:
        return await reply(it, 'この注文は自動で再開できません。アップロード済みか不明な場合は手動確認が必要です。')
    store.order(order_id, state=row['resume_state'])
    it.client.service.submit(order_id)
    await reply(it, '再課金せず処理を再開しました。')

class Bot(commands.Bot):

    async def setup_hook(self):
        self.service = Service(self, store, load_catalog(ROOT))
        self.add_view(PublicPanel(self.service))
        for row in store.read('orders.json').values():
            self.add_view(OrderView(self.service, row['id']))
        self.tree.add_command(nyanko)
        self.tree.add_command(admin)
        await self.tree.sync()
        self.service.recover()
        self.retry_deliveries.start()

    async def on_ready(self):
        await self.change_presence(activity=discord.Game(name='Created by @h94y'))

    @tasks.loop(minutes=1)
    async def retry_deliveries(self):
        if not self.is_ready():
            return
        for row in store.read('orders.json').values():
            if row['state'] == 'completed':
                async with self.service.locks.setdefault(row['id'], asyncio.Lock()):
                    await self.service.report(row)
            if row['state'] == 'completed' and (not row.get('delivered')):
                try:
                    async with self.service.locks.setdefault(row['id'], asyncio.Lock()):
                        await self.service.deliver(row)
                except discord.HTTPException:
                    continue

    async def close(self):
        self.retry_deliveries.cancel()
        if hasattr(self, 'service'):
            await self.service.close()
        await super().close()

def run():
    path = ROOT / 'config.json'
    config = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    token = config.get('token') or os.getenv('TOKEN') or os.getenv('DISCORD_TOKEN')
    owner = int(config.get('owner_id') or os.getenv('OWNER_ID', ''))
    if not token or owner <= 0:
        raise SystemExit('config.jsonにtokenとowner_idを設定してください。')
    if config.get('game_version'):
        os.environ['GAME_VERSION'] = config['game_version']
    Bot(command_prefix='$', intents=discord.Intents.default(), help_command=None, owner_id=owner).run(token)
if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    run()
