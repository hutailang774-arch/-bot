import asyncio
import io
import json
import re
import uuid
import discord
from discord import app_commands, ui
from catalog import CATEGORIES, selections
from payments import extract_link
from kinako_paypay_link_info import LinkInfoError

async def reply(it, content=None, **kwargs):
    kwargs.update(ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
    if it.response.is_done():
        return await it.followup.send(content, **kwargs)
    return await it.response.send_message(content, **kwargs)

def catalog_embeds(service, seller):
    prices = service.prices(seller)
    embeds = []
    for index, title in enumerate(CATEGORIES):
        lines = [f"・{row['name']} … **{prices.get(row['id'], row['price']):,}円**" for row in service.catalog.values() if row['category'] == index]
        embeds.append(discord.Embed(title=title, description='\n'.join(lines), color=5793266))
    return embeds

def cart_embed(cart):
    rows = cart.service.catalog
    prices = cart.service.prices(cart.seller)
    lines = []
    for item_id in sorted(cart.selected, key=list(rows).index):
        row = rows[item_id]
        value = ''
        if row['value'] is None:
            value = f'：{cart.values[item_id]}' if item_id in cart.values else '：未入力'
        lines.append(f"{row['name']}{value} … {prices.get(item_id, row['price']):,}円")
    embed = discord.Embed(title='注文内容の確認', description='\n'.join(lines) or '各カテゴリからメニューを選択してください。', color=5793266)
    total = sum((prices.get(i, rows[i]['price']) for i in cart.selected))
    embed.add_field(name='合計', value=f'**{total:,}円**', inline=False)
    embed.set_footer(text='指定メニューは追加する数量ではなく、設定後の数値です。')
    return embed

class CategorySelect(ui.Select):

    def __init__(self, service, category, cart=None):
        options = [discord.SelectOption(label=row['name'], value=row['id'], default=cart is not None and row['id'] in cart.selected) for row in service.catalog.values() if row['category'] == category]
        super().__init__(placeholder=CATEGORIES[category] + ' から選ぶ 複数可', options=options, min_values=0, max_values=len(options), row=category, custom_id=f'nyanko:category:{category}')
        self.service, self.category, self.cart = (service, category, cart)

    async def callback(self, it):
        if self.cart is None:
            config = self.service.store.read('panels.json').get(str(it.message.id))
            if not config or it.guild_id != config['guild']:
                return await reply(it, 'パネル設定が見つかりません。')
            cart = Cart(self.service, it.user.id, config['seller'], it.guild_id)
        else:
            cart = self.cart
        cart.selected.difference_update((i for i, row in self.service.catalog.items() if row['category'] == self.category))
        cart.selected.update(self.values)
        cart.order_id = uuid.uuid4().hex
        view = CartView(cart)
        if self.cart is None:
            await reply(it, embed=cart_embed(cart), view=view)
        else:
            await it.response.edit_message(embed=cart_embed(cart), view=view)

class PublicPanel(ui.View):

    def __init__(self, service):
        super().__init__(timeout=None)
        for category in range(4):
            self.add_item(CategorySelect(service, category))

class Cart:

    def __init__(self, service, buyer, seller, guild):
        self.service, self.buyer, self.seller, self.guild = (service, buyer, seller, guild)
        self.selected, self.values = (set(), {})
        self.order_id = uuid.uuid4().hex

    def missing(self):
        return [self.service.catalog[i] for i in self.service.catalog if i in self.selected and self.service.catalog[i]['value'] is None and (i not in self.values)]

    def items(self):
        return selections(self.service.catalog, self.selected, self.values, self.service.prices(self.seller))

class ValuesModal(ui.Modal, title='指定する数値を入力'):

    def __init__(self, cart):
        super().__init__(timeout=600)
        self.cart, self.inputs = (cart, [])
        for row in cart.missing()[:5]:
            field = ui.TextInput(label=row['name'][:45], placeholder=f"{row['minimum']}〜{row['maximum']}", max_length=10)
            self.inputs.append((row, field))
            self.add_item(field)

    async def on_submit(self, it):
        if it.user.id != self.cart.buyer:
            return await reply(it, '注文者本人のみ操作できます。')
        values = {}
        for row, field in self.inputs:
            text = field.value.strip()
            if not re.fullmatch('[0-9]+', text) or not row['minimum'] <= int(text) <= row['maximum']:
                return await reply(it, f"{row['name']}は{row['minimum']}〜{row['maximum']}で入力してください。")
            values[row['id']] = int(text)
        self.cart.values.update(values)
        self.cart.order_id = uuid.uuid4().hex
        await reply(it, embed=cart_embed(self.cart), view=CartView(self.cart))

class CartView(ui.View):

    def __init__(self, cart):
        super().__init__(timeout=900)
        self.cart = cart
        for category in range(4):
            self.add_item(CategorySelect(cart.service, category, cart))

    async def interaction_check(self, it):
        if it.user.id == self.cart.buyer:
            return True
        await reply(it, '注文者本人のみ操作できます。')
        return False

    @ui.button(label='指定値を入力', style=discord.ButtonStyle.secondary, row=4)
    async def values(self, it, button):
        if not self.cart.missing():
            return await reply(it, '指定値が必要なメニューはありません。')
        await it.response.send_modal(ValuesModal(self.cart))

    @ui.button(label='購入する', style=discord.ButtonStyle.success, row=4)
    async def purchase(self, it, button):
        if self.cart.missing():
            return await it.response.send_modal(ValuesModal(self.cart))
        try:
            rows = self.cart.items()
        except ValueError as error:
            return await reply(it, str(error))
        await it.response.send_modal(OrderModal(self.cart, rows))

    @ui.button(label='選択をクリア', style=discord.ButtonStyle.secondary, row=4)
    async def clear(self, it, button):
        self.cart.selected.clear()
        self.cart.values.clear()
        self.cart.order_id = uuid.uuid4().hex
        await it.response.edit_message(embed=cart_embed(self.cart), view=CartView(self.cart))

class OrderModal(ui.Modal, title='代行の購入情報'):
    transfer = ui.TextInput(label='引継ぎコード', min_length=6, max_length=12)
    pin = ui.TextInput(label='認証番号', min_length=4, max_length=4)
    link = ui.TextInput(label='PayPay送金リンク', max_length=500, required=False)

    def __init__(self, cart, rows):
        super().__init__(timeout=600)
        self.cart, self.rows = (cart, rows)

    async def on_submit(self, it):
        cart = self.cart
        if it.user.id != cart.buyer or it.guild_id != cart.guild:
            return await reply(it, '注文者本人のみ操作できます。')
        if not re.fullmatch('[A-Za-z0-9]{6,12}', self.transfer.value.strip()) or not re.fullmatch('[0-9]{4}', self.pin.value.strip()):
            return await reply(it, '引継ぎコードと4桁の認証番号を確認してください。')
        try:
            if cart.items() != self.rows:
                raise ValueError('価格が変更されました。注文画面を開き直してください。')
            total = sum((r['price'] for r in self.rows))
            code = extract_link(self.link.value) if total else ''
            order = cart.service.create(cart.order_id, cart.buyer, cart.seller, cart.guild, self.rows, self.transfer.value.strip(), self.pin.value.strip(), code)
        except (ValueError, LinkInfoError) as error:
            return await reply(it, str(error))
        await it.response.defer(ephemeral=True)
        try:
            await it.user.send(embed=discord.Embed(title='注文を受け付けました', description=f"注文番号: `{order['id']}`\n結果はこのDMへ送ります。", color=5793266), view=OrderView(cart.service, order['id']), allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            return await reply(it, 'DMを送信できません。DMを許可して、同じ内容で再度入力してください。決済は開始していません。')
        await reply(it, '注文を受け付けました。決済を確認し、代行が完了したらDMでお知らせします。', view=OrderView(cart.service, order['id']))
        cart.service.submit(order['id'])

def order_embed(order):
    states = {'pending': '受付待ち', 'paying': '決済確認中', 'unknown': '受取確認待ち', 'held': '受取保留', 'auth_required': '販売者のPayPay再登録待ち', 'paid': '入金確認済み', 'downloaded': '編集待ち', 'prepared': 'アップロード待ち', 'uploading': 'アップロード中', 'review': '管理者による確認待ち', 'completed': '完了', 'cancelled': '取消'}
    message = states.get(order['state'], '確認中')
    if order['state'] == 'held':
        message += '\nPayPayアプリで保留を解除して、再確認してください。'
    elif order['state'] == 'unknown':
        message += '\n再送金せず、再確認してください。'
    elif order['state'] == 'auth_required':
        message += '\n販売者にPayPay口座の再登録を依頼してください。再送金は不要です。'
    elif order['state'] == 'review':
        message += '\n注文番号を管理者へお伝えください。再送金は不要です。'
    elif order['state'] == 'pending' and order.get('message'):
        message += '\n' + order['message']
    embed = discord.Embed(title='注文状況', description=message, color=5793266)
    embed.add_field(name='合計', value=f"{order['total']:,}円")
    embed.set_footer(text=f"注文番号: {order['id']}")
    return embed

class OrderView(ui.View):

    def __init__(self, service, order_id):
        super().__init__(timeout=None)
        self.service, self.order_id = (service, order_id)
        button = ui.Button(label='状況を確認・再確認', style=discord.ButtonStyle.primary, custom_id=f'nyanko:order:{order_id}')
        button.callback = self.check
        self.add_item(button)
        resend = ui.Button(label='結果をDMへ再送', style=discord.ButtonStyle.secondary, custom_id=f'nyanko:resend:{order_id}')
        resend.callback = self.resend
        self.add_item(resend)

    async def resend(self, it):
        row = self.service.store.read('orders.json').get(self.order_id)
        if not row or row['buyer'] != it.user.id or row['state'] != 'completed':
            return await reply(it, '完了済みの注文を購入者本人が操作してください。')
        await it.response.defer(ephemeral=True)
        async with self.service.locks.setdefault(self.order_id, asyncio.Lock()):
            row = self.service.store.order(self.order_id, delivered=False, delivery_attempt=None)
            try:
                await self.service.deliver(row)
            except discord.HTTPException:
                return await reply(it, 'DMを許可して再度お試しください。')
        await reply(it, '引継ぎ情報をDMへ再送しました。')

    async def check(self, it):
        row = self.service.store.read('orders.json').get(self.order_id)
        if not row or row['buyer'] != it.user.id:
            return await reply(it, '購入者本人のみ操作できます。')
        await it.response.defer(ephemeral=True)
        row = await self.service.process(self.order_id)
        if row['state'] == 'completed':
            try:
                await self.service.deliver(row)
            except discord.HTTPException:
                return await reply(it, '代行は完了しています。DMを許可して再確認してください。')
        await reply(it, embed=order_embed(row))
