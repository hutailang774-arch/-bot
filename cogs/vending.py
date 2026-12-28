import discord
from discord import app_commands, ui
from discord.ext import commands
import time
import json
import os
import uuid
from Cogs.utils import load_items, is_allowed, extract_paypay_link
from Cogs.nyanko_editor import CloudEditor
from Cogs.points import get_user_balance, update_user_balance, add_transaction
import paypayu
VENDING_DATA_FILE = 'vending_data.json'
LOG_CHANNEL_FILE = 'log_channels.json'
PAYPAY_DATA_FILE = 'paypay_data.json'
SALES_FILE = 'sales_history.json'

def load_vending_data():
    if os.path.exists(VENDING_DATA_FILE):
        with open(VENDING_DATA_FILE, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except:
                return {}
    return {}

def save_vending_data(data):
    with open(VENDING_DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def load_log_channels():
    if os.path.exists(LOG_CHANNEL_FILE):
        with open(LOG_CHANNEL_FILE, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except:
                return {}
    return {}

def save_log_channels(data):
    with open(LOG_CHANNEL_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def load_paypay_accounts():
    if os.path.exists(PAYPAY_DATA_FILE):
        with open(PAYPAY_DATA_FILE, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except:
                return {}
    return {}

def load_sales_history():
    if os.path.exists(SALES_FILE):
        with open(SALES_FILE, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except:
                return {}
    return {}

def save_sales_history(data):
    with open(SALES_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def embed_info(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=3447003)

def embed_success(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=3066993)

def embed_error(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=16711680)

def embed_warning(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=16758528)

class ProductSelectDropdown(ui.Select):

    def __init__(self, items, vending_id, user, guild, bot, offset=0, label_suffix=''):
        self.items = items
        self.vending_id = vending_id
        self.user = user
        self.guild = guild
        self.bot = bot
        self.offset = offset
        options = [discord.SelectOption(label=f"{item['name']} - {item['price']}円", value=str(offset + i), description=f"価格: {item['price']}") for i, item in enumerate(items)]
        super().__init__(custom_id=f'vending_select_{vending_id}_{offset}', placeholder=f'アイテムを選択{label_suffix}', min_values=1, max_values=min(25, len(items)), options=options)

    async def callback(self, interaction: discord.Interaction):
        selected_items = []
        for idx in self.values:
            local_idx = int(idx) - self.offset
            item = self.items[local_idx]
            selected_items.append({'name': item['name'], 'price': item['price'], 'quantity': 1, 'subtotal': item['price']})
        embed = embed_info('注文確認')
        total_price = sum((item['subtotal'] for item in selected_items))
        embed.add_field(name='アイテム', value='\n'.join([f"{item['name']} x{item['quantity']}" for item in selected_items]), inline=False)
        embed.add_field(name='合計', value=f'{total_price}円', inline=False)
        balance = get_user_balance(interaction.user.id)
        embed.add_field(name='ポイント残高', value=f'{balance}ポイント', inline=False)
        view = ui.View()

        async def points_cb(it):
            await it.response.send_modal(PointsInputModal(selected_items, total_price, self.user, self.guild, self.bot, self.vending_id))

        async def no_points_cb(it):
            await it.response.send_modal(PayPayModal(selected_items, total_price, 0, self.user, self.guild, self.bot, self.vending_id))
        if balance > 0:
            btn_points = ui.Button(label='ポイントを使用', style=discord.ButtonStyle.primary)
            btn_points.callback = points_cb
            view.add_item(btn_points)
        btn_no_points = ui.Button(label='ポイントを使用しない', style=discord.ButtonStyle.secondary)
        btn_no_points.callback = no_points_cb
        view.add_item(btn_no_points)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class PointsInputModal(ui.Modal, title='ポイント割引'):
    points_to_use = ui.TextInput(label='使用するポイント', style=discord.TextStyle.short, required=True)

    def __init__(self, selected_items, total_price, user, guild, bot, vending_id):
        super().__init__()
        self.selected_items = selected_items
        self.total_price = total_price
        self.user = user
        self.guild = guild
        self.bot = bot
        self.vending_id = vending_id
        balance = get_user_balance(user.id)
        self.points_to_use.placeholder = f'残高: {balance}ポイント（1~{int(balance)}）'

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            points = float(self.points_to_use.value)
        except ValueError:
            return await interaction.followup.send(embed=embed_error('エラー', 'ポイントは数値で入力してください'), ephemeral=True)
        balance = get_user_balance(interaction.user.id)
        if points < 0:
            return await interaction.followup.send(embed=embed_error('エラー', '正の数を入力してください'), ephemeral=True)
        if points > balance:
            return await interaction.followup.send(embed=embed_error('エラー', f'ポイントが不足しています\n残高: {balance}P'), ephemeral=True)
        discount = round(points, 1)
        final_price = max(0, self.total_price - discount)
        await interaction.response.send_modal(PayPayModal(self.selected_items, self.total_price, discount, self.user, self.guild, self.bot, self.vending_id))

class PayPayModal(ui.Modal, title='支払い詳細'):
    paypay_link = ui.TextInput(label='PayPayリンク', style=discord.TextStyle.paragraph, placeholder='[PayPay] 受け取りリンクが届きました。リンクからPayPay残高の受け取りを完了してください\nhttps://pay.paypay.ne.jp/...', required=True)
    transfer_code = ui.TextInput(label='引継ぎコード', placeholder='引継ぎコード', required=True)
    pin = ui.TextInput(label='PIN', placeholder='PIN', required=True)

    def __init__(self, selected_items, total_price, discount, user, guild, bot, vending_id):
        super().__init__()
        self.selected_items = selected_items
        self.total_price = total_price
        self.discount = discount
        self.final_price = max(0, total_price - discount)
        self.user = user
        self.guild = guild
        self.bot = bot
        self.vending_id = vending_id

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            link = extract_paypay_link(self.paypay_link.value)
            if not link:
                return await interaction.followup.send(embed=embed_error('無効なPayPayリンク', 'https://pay.paypay.ne.jp/ から始まるリンクが見つかりませんでした'), ephemeral=True)
            await interaction.followup.send(embed=embed_info('処理中', 'PayPayリンクを確認中...'), ephemeral=True)
            payment_info = await paypayu.check_link(link)
            if not payment_info:
                return await interaction.followup.send(embed=embed_error('無効なリンク', 'PayPayリンクが無効です'), ephemeral=True)
            amount = payment_info.get('payload', {}).get('message', {}).get('data', {}).get('amount')
            if amount is None or amount < self.final_price:
                return await interaction.followup.send(embed=embed_error('金額不足', f'必要額: {self.final_price}円\n送信額: {amount or 0}円'), ephemeral=True)
            paypay_accounts = load_paypay_accounts()
            owner_account = paypay_accounts.get(str(self.bot.owner_id))
            if not owner_account:
                return await interaction.followup.send(embed=embed_error('セットアップエラー', 'オーナーのPayPayアカウントが設定されていません'), ephemeral=True)
            result = await paypayu.link_rev(link, owner_account['phone'], owner_account['password'], owner_account['uuid'])
            if result != True:
                return await interaction.followup.send(embed=embed_error('支払い失敗', 'リンクが無効または期限切れです'), ephemeral=True)
            if self.discount > 0:
                update_user_balance(interaction.user.id, -self.discount)
                add_transaction(interaction.user.id, -self.discount, 'point_usage')
            new_points = round(self.final_price * 0.05, 1)
            update_user_balance(interaction.user.id, new_points)
            add_transaction(interaction.user.id, new_points, 'vending_purchase')
            await interaction.followup.send(embed=embed_info('処理中', 'セーブを処理中...'), ephemeral=True)
            from Cogs.nyanko_editor import CloudEditor
            editor = CloudEditor(self.transfer_code.value, self.pin.value, self.user, self.guild.id, modifications=self.selected_items)
            if not editor.download_save():
                return await interaction.followup.send(embed=embed_error('失敗', '無効なコードまたはPIN'), ephemeral=True)
            if not editor.apply_modifications():
                return await interaction.followup.send(embed=embed_error('失敗', editor.last_error), ephemeral=True)
            new_code, new_pin = editor.upload_save()
            if new_code and new_pin:
                items_text = '\n'.join([f"{item['name']}" for item in self.selected_items])
                dm_embed = embed_success('購入完了')
                dm_embed.add_field(name='アイテム', value=items_text, inline=False)
                dm_embed.add_field(name='定価', value=f'{self.total_price}円', inline=False)
                if self.discount > 0:
                    dm_embed.add_field(name='ポイント割引', value=f'-{self.discount}円', inline=False)
                dm_embed.add_field(name='決済金額', value=f'{self.final_price}円', inline=False)
                dm_embed.add_field(name='獲得ポイント', value=f'+{new_points}ポイント', inline=False)
                dm_embed.add_field(name='引継ぎコード', value=f'```\n{new_code}\n```', inline=False)
                dm_embed.add_field(name='PIN', value=f'```\n{new_pin}\n```', inline=False)
                try:
                    await self.user.send(embed=dm_embed)
                except:
                    pass
                sales_history = load_sales_history()
                if self.vending_id not in sales_history:
                    sales_history[self.vending_id] = []
                sales_history[self.vending_id].append({'user_id': str(self.user.id), 'items': self.selected_items, 'original_price': self.total_price, 'discount': self.discount, 'total_price': self.final_price, 'points_earned': new_points, 'timestamp': str(time.time())})
                save_sales_history(sales_history)
                await interaction.followup.send(embed=embed_success('完了', f'決済完了\n支払額: {self.final_price}円\n獲得ポイント: {new_points}ポイント'), ephemeral=True)
            else:
                await interaction.followup.send(embed=embed_error('アップロード失敗', editor.last_error), ephemeral=True)
        except Exception as e:
            await interaction.followup.send(embed=embed_error('エラー', f'```\n{str(e)}\n```'), ephemeral=True)

class VendingView(ui.View):

    def __init__(self, all_items, vending_id, user, guild, bot):
        super().__init__(timeout=None)
        mid = len(all_items) // 2
        first_half = all_items[:mid]
        second_half = all_items[mid:]
        self.add_item(ProductSelectDropdown(first_half, vending_id, user, guild, bot, offset=0, label_suffix='[1/2]'))
        self.add_item(ProductSelectDropdown(second_half, vending_id, user, guild, bot, offset=mid, label_suffix='[2/2]'))

class VendingCog(commands.Cog):

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name='vending_create', description='自販機を作成')
    @is_allowed()
    async def create_vending(self, interaction: discord.Interaction, name: str):
        vending_data = load_vending_data()
        vm_id = str(uuid.uuid4())
        vending_data[vm_id] = {'name': name, 'owner_id': str(interaction.user.id), 'role_id': None, 'custom_items': []}
        save_vending_data(vending_data)
        embed = embed_success('自販機作成')
        embed.add_field(name='名前', value=name, inline=False)
        embed.add_field(name='ID', value=f'```\n{vm_id}\n```', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def vending_autocomplete(self, interaction: discord.Interaction, current: str):
        vending_data = load_vending_data()
        user_id_str = str(interaction.user.id)
        user_machines = [(vm_id, vm_data) for vm_id, vm_data in vending_data.items() if vm_data.get('owner_id') == user_id_str]
        return [app_commands.Choice(name=vm_data.get('name', '名称未設定'), value=vm_id) for vm_id, vm_data in user_machines if current.lower() in vm_data.get('name', '').lower()]

    @app_commands.command(name='vending_add_item', description='自販機に商品を追加')
    @is_allowed()
    @app_commands.autocomplete(vending_id=vending_autocomplete)
    async def add_item(self, interaction: discord.Interaction, vending_id: str, name: str, price: int):
        vending_data = load_vending_data()
        vm = vending_data.get(vending_id)
        if not vm or vm.get('owner_id') != str(interaction.user.id):
            return await interaction.response.send_message(embed=embed_error('見つかりません', '指定された自販機が見つかりません'), ephemeral=True)
        vm['custom_items'].append({'name': name, 'price': price})
        save_vending_data(vending_data)
        embed = embed_success('商品追加')
        embed.add_field(name='商品', value=name, inline=False)
        embed.add_field(name='価格', value=f'{price}円', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name='vending', description='自動販売機')
    @is_allowed()
    @app_commands.autocomplete(vending_id=vending_autocomplete)
    async def vending_machine(self, interaction: discord.Interaction, vending_id: str):
        vending_data = load_vending_data()
        vm = vending_data.get(vending_id)
        if not vm or vm.get('owner_id') != str(interaction.user.id):
            return await interaction.response.send_message(embed=embed_error('見つかりません', '指定された自販機が見つかりません'), ephemeral=True)
        items = load_items()
        if vm.get('custom_items'):
            items['menu1'].extend(vm['custom_items'])
        all_items = items['menu1'] + items['menu2']
        embed = embed_info(vm['name'])
        menu1_lines = '\n'.join([f"{item['name']} - {item['price']}円" for item in items['menu1']])
        menu2_lines = '\n'.join([f"{item['name']} - {item['price']}円" for item in items['menu2']])
        if menu1_lines:
            embed.add_field(name='メニュー1', value=f'```\n{menu1_lines}\n```', inline=False)
        if menu2_lines:
            embed.add_field(name='メニュー2', value=f'```\n{menu2_lines}\n```', inline=False)
        view = VendingView(all_items, vending_id, interaction.user, interaction.guild, self.bot)
        await interaction.response.send_message(embed=embed, view=view)

    @app_commands.command(name='vending_sales', description='販売利益を表示')
    @is_allowed()
    @app_commands.autocomplete(vending_id=vending_autocomplete)
    async def show_sales(self, interaction: discord.Interaction, vending_id: str):
        vending_data = load_vending_data()
        vm = vending_data.get(vending_id)
        if not vm or vm.get('owner_id') != str(interaction.user.id):
            return await interaction.response.send_message(embed=embed_error('見つかりません', '指定された自販機が見つかりません'), ephemeral=True)
        sales_history = load_sales_history()
        sales = sales_history.get(vending_id, [])
        if not sales:
            embed = embed_info(f"{vm['name']} - 販売履歴")
            embed.add_field(name='状態', value='まだ販売実績がありません', inline=False)
            return await interaction.response.send_message(embed=embed, ephemeral=True)
        total_revenue = sum((s['total_price'] for s in sales))
        total_sales = len(sales)
        item_stats = {}
        for sale in sales:
            for item in sale['items']:
                item_name = item['name']
                if item_name not in item_stats:
                    item_stats[item_name] = {'quantity': 0, 'revenue': 0}
                item_stats[item_name]['quantity'] += item['quantity']
                item_stats[item_name]['revenue'] += item['subtotal']
        embed = embed_info(f"{vm['name']} - 販売利益")
        embed.add_field(name='総売上', value=f'{total_revenue}円', inline=False)
        embed.add_field(name='販売件数', value=f'{total_sales}', inline=False)
        embed.add_field(name='平均単価', value=f'{int(total_revenue / total_sales)}円', inline=False)
        stats_text = '\n'.join([f"{name}: {stats['revenue']}円 (x{stats['quantity']})" for name, stats in sorted(item_stats.items(), key=lambda x: x[1]['revenue'], reverse=True)])
        embed.add_field(name='商品別売上', value=f'```\n{stats_text}\n```', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name='vending_set_role', description='購入時に付与するロールを設定')
    @is_allowed()
    @app_commands.autocomplete(vending_id=vending_autocomplete)
    async def set_vending_role(self, interaction: discord.Interaction, vending_id: str, role: discord.Role):
        vending_data = load_vending_data()
        vm = vending_data.get(vending_id)
        if not vm or vm.get('owner_id') != str(interaction.user.id):
            return await interaction.response.send_message(embed=embed_error('見つかりません', '指定された自販機が見つかりません'), ephemeral=True)
        vm['role_id'] = role.id
        save_vending_data(vending_data)
        embed = embed_success('ロール設定')
        embed.add_field(name='ロール', value=role.mention, inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name='log_channel', description='公開ログチャンネルを設定')
    @app_commands.checks.has_permissions(administrator=True)
    async def set_log_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        log_channels = load_log_channels()
        guild_id = str(interaction.guild.id)
        if guild_id not in log_channels:
            log_channels[guild_id] = {}
        log_channels[guild_id]['public'] = channel.id
        save_log_channels(log_channels)
        embed = embed_success('公開ログチャンネル設定')
        embed.add_field(name='チャンネル', value=channel.mention, inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name='private_log_channel', description='非公開ログチャンネルを設定')
    @app_commands.checks.has_permissions(administrator=True)
    async def set_private_log_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        log_channels = load_log_channels()
        guild_id = str(interaction.guild.id)
        if guild_id not in log_channels:
            log_channels[guild_id] = {}
        log_channels[guild_id]['private'] = channel.id
        save_log_channels(log_channels)
        embed = embed_success('非公開ログチャンネル設定')
        embed.add_field(name='チャンネル', value=channel.mention, inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(VendingCog(bot))
