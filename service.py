import asyncio
import importlib.util
import logging
import time
import uuid
import discord
from editor import Editor, EditError
from payments import Payments
from kinako_paypay_link_info import LinkInfoError
from auto_vouch import AutoVouch
log = logging.getLogger(__name__)
UNFINISHED = {'pending', 'paying', 'unknown', 'held', 'auth_required', 'paid', 'downloaded', 'prepared', 'uploading', 'review'}

class Service:

    def __init__(self, bot, store, catalog):
        self.bot, self.store, self.catalog = (bot, store, catalog)
        self.payments = Payments(store)
        self.editor = Editor(store)
        self.locks = {}
        self.game_lock = asyncio.Lock()
        self.active_tasks = set()
        self.reports = AutoVouch(bot, store)

    async def report(self, row):
        try:
            await self.reports.send(row)
        except (discord.HTTPException, OSError):
            log.warning('Automatic report pending for order %s', row['id'])

    def prices(self, seller):
        return self.store.read('prices.json').get(str(seller), {})

    def create(self, order_id, buyer, seller, guild, items, transfer, pin, link_code):
        if importlib.util.find_spec('bcsfe') is None:
            raise ValueError('bcsfeが未導入のため、決済を開始できません。管理者にご連絡ください。')

        def insert(data):
            old = data.get(order_id)
            if old:
                if old['buyer'] != buyer or old['guild'] != guild or old['seller'] != seller:
                    raise ValueError('注文者が異なります。')
                if old['state'] not in {'pending', 'auth_required'}:
                    return old
                receipt = self.store.read('receipts.json').get(old['link_code'], {})
                if receipt.get('last_accept') and old['link_code'] != link_code:
                    raise ValueError('受取確認中です。同じリンクで再確認してください。')
                if receipt.get('last_accept') and (old['transfer'], old['pin']) != (transfer, pin):
                    raise ValueError('受取確認中のため、引継ぎ情報を変更できません。')
                old.update(link_code=link_code, transfer=transfer, pin=pin)
                return old
            if any((r['buyer'] == buyer and r['state'] in UNFINISHED for r in data.values())):
                raise ValueError('確認待ちの注文があります。/にゃんこ 注文 から確認してください。')
            if sum((r['state'] in UNFINISHED for r in data.values())) >= 100:
                raise ValueError('現在の受付が上限に達しています。時間をおいてお試しください。')
            row = dict(id=order_id, buyer=buyer, seller=seller, guild=guild, items=items, total=sum((r['price'] for r in items)), transfer=transfer, pin=pin, link_code=link_code, state='paid' if sum((r['price'] for r in items)) == 0 else 'pending', created=int(time.time()))
            data[order_id] = row
            return row
        return self.store.update('orders.json', insert)

    async def process(self, order_id):
        async with self.locks.setdefault(order_id, asyncio.Lock()):
            row = self.store.read('orders.json')[order_id]
            if row['state'] == 'completed':
                await self.report(row)
                return row
            if row['state'] in {'cancelled', 'review'}:
                return row
            if row['state'] in {'pending', 'paying', 'held', 'unknown', 'auth_required'}:
                self.store.order(order_id, state='paying')
                try:
                    result = await self.payments.confirm(row)
                except Exception as error:
                    receipt = self.store.read('receipts.json').get(row['link_code'], {})
                    state = 'pending' if isinstance(error, LinkInfoError) and (not receipt.get('last_accept')) else 'unknown'
                    row = self.store.order(order_id, state=state, error_type=type(error).__name__)
                    if isinstance(error, LinkInfoError):
                        row = self.store.order(order_id, message=str(error))
                    return row
                state = 'paid' if result == 'completed' else result
                row = self.store.order(order_id, state=state)
            if row['state'] in {'paid', 'downloaded', 'prepared'}:
                async with self.game_lock:
                    try:
                        row = await asyncio.to_thread(self.editor.run, row)
                    except Exception as error:
                        current = self.store.read('orders.json')[order_id]
                        row = self.store.order(order_id, state='review', resume_state=current['state'], error_type=type(error).__name__, error_hint=str(error) if isinstance(error, EditError) else 'ライブラリまたは通信の詳細確認が必要です。')
                        log.warning('Order %s requires review: %s', order_id, type(error).__name__)
            if row['state'] == 'completed':
                if not row.get('completed_at'):
                    row = self.store.order(order_id, completed_at=time.time())
                await self.report(row)
                try:
                    await self.deliver(row)
                except discord.HTTPException:
                    pass
            return row

    async def deliver(self, row):
        if row.get('delivered'):
            return
        user = self.bot.get_user(row['buyer']) or await self.bot.fetch_user(row['buyer'])
        channel = await user.create_dm()
        marker = f"注文番号: {row['id']}"
        if row.get('delivery_attempt'):
            import datetime
            after = datetime.datetime.fromtimestamp(row['delivery_attempt'] - 5, datetime.timezone.utc)
            async for message in channel.history(limit=None, after=after):
                if message.author.id == self.bot.user.id and message.embeds and (message.embeds[0].footer.text == marker):
                    self.store.order(row['id'], delivered=True)
                    return
        self.store.order(row['id'], delivery_attempt=row.get('delivery_attempt') or time.time())
        embed = discord.Embed(title='代行完了', description='ゲームの引継ぎ画面で入力してください。', color=discord.Color.green())
        embed.add_field(name='引継ぎコード', value=f"`{row['result_transfer']}`", inline=False)
        embed.add_field(name='認証番号', value=f"`{row['result_pin']}`", inline=False)
        embed.set_footer(text=marker)
        await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        self.store.order(row['id'], delivered=True)

    def submit(self, order_id):

        async def run():
            row = await self.process(order_id)
            if row['state'] != 'completed' and row.get('notified_state') != row['state']:
                from ui import OrderView, order_embed
                try:
                    user = self.bot.get_user(row['buyer']) or await self.bot.fetch_user(row['buyer'])
                    await user.send(embed=order_embed(row), view=OrderView(self, order_id), allowed_mentions=discord.AllowedMentions.none())
                    self.store.order(order_id, notified_state=row['state'])
                except discord.HTTPException:
                    pass
        task = asyncio.create_task(run())
        self.active_tasks.add(task)

        def done(task):
            self.active_tasks.discard(task)
            if not task.cancelled() and task.exception() is not None:
                log.warning('Order worker failed: %s', type(task.exception()).__name__)
        task.add_done_callback(done)

    def recover(self):
        for order_id, row in self.store.read('orders.json').items():
            if row['state'] == 'uploading':
                self.store.order(order_id, state='review', resume_state='uploading')
            elif row['state'] in {'paid', 'downloaded', 'prepared'}:
                self.submit(order_id)

    async def close(self):
        if self.active_tasks:
            await asyncio.gather(*tuple(self.active_tasks), return_exceptions=True)
