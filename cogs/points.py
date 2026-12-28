import discord
from discord import app_commands, ui
from discord.ext import commands
import json
import os
from datetime import datetime
from typing import Optional
import uuid
POINTS_DATA_FILE = 'points_data.json'
CONFIG_FILE = 'config.json'

def load_points_data():
    if os.path.exists(POINTS_DATA_FILE):
        with open(POINTS_DATA_FILE, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except:
                return {'users': {}, 'transactions': [], 'withdrawals': []}
    return {'users': {}, 'transactions': [], 'withdrawals': []}

def save_points_data(data):
    with open(POINTS_DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def load_config():
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {'withdrawal_channel_id': None}

def save_config(data):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def embed_success(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=3066993)

def embed_error(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=16711680)

def embed_info(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=3447003)

def embed_warning(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=16758528)

def get_user_balance(user_id: int) -> float:
    data = load_points_data()
    return float(data['users'].get(str(user_id), {}).get('balance', 0))

def add_transaction(user_id: int, amount: float, reason: str, executor_id: Optional[int]=None):
    data = load_points_data()
    data['transactions'].append({'user_id': str(user_id), 'amount': round(amount, 1), 'reason': reason, 'executor_id': str(executor_id) if executor_id else None, 'timestamp': datetime.now().isoformat()})
    save_points_data(data)

def update_user_balance(user_id: int, amount: float):
    data = load_points_data()
    user_id_str = str(user_id)
    if user_id_str not in data['users']:
        data['users'][user_id_str] = {'balance': 0, 'last_withdrawal_month': None, 'last_withdrawal_date': None}
    data['users'][user_id_str]['balance'] = round(data['users'][user_id_str]['balance'] + amount, 1)
    save_points_data(data)

class PersistentPointsPanelView(ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label='残高確認', style=discord.ButtonStyle.primary, custom_id='points_balance')
    async def balance_button(self, interaction: discord.Interaction, button: ui.Button):
        balance = get_user_balance(interaction.user.id)
        embed = embed_info('ポイント残高')
        embed.add_field(name='残高', value=f'{balance}ポイント', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @ui.button(label='取引履歴', style=discord.ButtonStyle.secondary, custom_id='points_history')
    async def history_button(self, interaction: discord.Interaction, button: ui.Button):
        data = load_points_data()
        user_transactions = [t for t in data['transactions'] if t['user_id'] == str(interaction.user.id)]
        if not user_transactions:
            embed = embed_info('取引履歴')
            embed.add_field(name='履歴', value='まだ取引がありません', inline=False)
            return await interaction.response.send_message(embed=embed, ephemeral=True)
        recent = sorted(user_transactions, key=lambda x: x['timestamp'], reverse=True)[:20]
        embed = embed_info('取引履歴')
        history_text = ''
        for t in recent:
            timestamp = datetime.fromisoformat(t['timestamp']).strftime('%Y-%m-%d %H:%M')
            sign = '+' if t['amount'] > 0 else ''
            reason_map = {'vending_purchase': '販売機購入', 'point_usage': 'ポイント割引使用', 'withdrawal': '出金申請', 'admin_add': '管理者加算', 'admin_sub': '管理者減算'}
            reason = reason_map.get(t['reason'], t['reason'])
            history_text += f"{timestamp} | {sign}{t['amount']}P | {reason}\n"
        embed.add_field(name='最新20件', value=f'```\n{history_text}\n```', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @ui.button(label='お得になった額', style=discord.ButtonStyle.success, custom_id='points_savings')
    async def savings_button(self, interaction: discord.Interaction, button: ui.Button):
        data = load_points_data()
        user_transactions = [t for t in data['transactions'] if t['user_id'] == str(interaction.user.id) and t['reason'] == 'point_usage']
        total_savings = sum((t['amount'] for t in user_transactions))
        embed = embed_info('お得になった額')
        embed.add_field(name='合計', value=f'{abs(total_savings)}円', inline=False)
        embed.add_field(name='使用回数', value=f'{len(user_transactions)}回', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @ui.button(label='出金申請', style=discord.ButtonStyle.danger, custom_id='points_withdraw')
    async def withdraw_button(self, interaction: discord.Interaction, button: ui.Button):
        balance = get_user_balance(interaction.user.id)
        if balance < 1000:
            embed = embed_error('出金申請', f'最少出金額は1000ポイントです\n現在の残高: {balance}ポイント')
            return await interaction.response.send_message(embed=embed, ephemeral=True)
        data = load_points_data()
        user_id_str = str(interaction.user.id)
        now = datetime.now()
        current_month = now.strftime('%Y-%m')
        today_withdrawals = [w for w in data['withdrawals'] if w['user_id'] == user_id_str and w['requested_at'].startswith(current_month)]
        if today_withdrawals:
            embed = embed_warning('出金申請', f"今月は既に出金申請しています\n申請日: {today_withdrawals[0]['requested_at'][:10]}")
            return await interaction.response.send_message(embed=embed, ephemeral=True)
        await interaction.response.send_modal(WithdrawalModal())

class WithdrawalModal(ui.Modal, title='出金申請'):
    amount = ui.TextInput(label='出金額（ポイント）', placeholder='1000以上1000単位で入力', required=True)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            amount = int(self.amount.value)
        except ValueError:
            return await interaction.followup.send(embed=embed_error('エラー', '出金額は数値で入力してください'), ephemeral=True)
        if amount < 1000:
            return await interaction.followup.send(embed=embed_error('エラー', '最小出金額は1000ポイントです'), ephemeral=True)
        if amount % 1000 != 0:
            return await interaction.followup.send(embed=embed_error('エラー', '出金額は1000単位で入力してください'), ephemeral=True)
        balance = get_user_balance(interaction.user.id)
        if balance < amount:
            return await interaction.followup.send(embed=embed_error('エラー', f'ポイントが不足しています\n必要: {amount}P, 残高: {balance}P'), ephemeral=True)
        data = load_points_data()
        withdrawal_id = str(uuid.uuid4())
        data['withdrawals'].append({'id': withdrawal_id, 'user_id': str(interaction.user.id), 'amount': amount, 'status': 'pending', 'requested_at': datetime.now().isoformat(), 'paypay_link': None, 'completed_at': None})
        save_points_data(data)
        config = load_config()
        channel_id = config.get('withdrawal_channel_id')
        if channel_id:
            channel = interaction.client.get_channel(int(channel_id))
            if channel:
                embed = embed_info('出金申請')
                embed.add_field(name='ユーザー', value=f'{interaction.user.mention} ({interaction.user.id})', inline=False)
                embed.add_field(name='出金額', value=f'{amount}ポイント', inline=False)
                embed.add_field(name='申請ID', value=f'```\n{withdrawal_id}\n```', inline=False)
                view = WithdrawalApprovalView(withdrawal_id)
                await channel.send(embed=embed, view=view)
        embed = embed_success('出金申請完了')
        embed.add_field(name='申請額', value=f'{amount}ポイント', inline=False)
        embed.add_field(name='ステータス', value='審査中', inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

class WithdrawalApprovalView(ui.View):

    def __init__(self, withdrawal_id: str):
        super().__init__(timeout=None)
        self.withdrawal_id = withdrawal_id

    @ui.button(label='✅ 承認', style=discord.ButtonStyle.success, custom_id='withdraw_approve')
    async def approve_button(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != interaction.client.owner_id:
            from Cogs.admin_vending import load_admin_users
            admin_users = load_admin_users()
            if interaction.user.id not in admin_users:
                return await interaction.response.send_message(embed=embed_error('権限がありません', '管理者のみ'), ephemeral=True)
        await interaction.response.send_modal(PayPayLinkModal(self.withdrawal_id))

    @ui.button(label='❌ 却下', style=discord.ButtonStyle.danger, custom_id='withdraw_reject')
    async def reject_button(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != interaction.client.owner_id:
            from Cogs.admin_vending import load_admin_users
            admin_users = load_admin_users()
            if interaction.user.id not in admin_users:
                return await interaction.response.send_message(embed=embed_error('権限がありません', '管理者のみ'), ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        data = load_points_data()
        withdrawal = next((w for w in data['withdrawals'] if w['id'] == self.withdrawal_id), None)
        if not withdrawal:
            return await interaction.followup.send(embed=embed_error('エラー', '出金申請が見つかりません'), ephemeral=True)
        withdrawal['status'] = 'rejected'
        save_points_data(data)
        try:
            user = await interaction.client.fetch_user(int(withdrawal['user_id']))
            embed = embed_error('出金申請却下')
            embed.add_field(name='金額', value=f"{withdrawal['amount']}ポイント", inline=False)
            embed.add_field(name='理由', value='管理者により却下されました', inline=False)
            await user.send(embed=embed)
        except:
            pass
        embed = embed_success('申請を却下しました')
        await interaction.followup.send(embed=embed, ephemeral=True)

class PayPayLinkModal(ui.Modal, title='PayPayリンク入力'):
    paypay_link = ui.TextInput(label='PayPayリンク', style=discord.TextStyle.paragraph, placeholder='https://pay.paypay.ne.jp/...', required=True)

    def __init__(self, withdrawal_id: str):
        super().__init__()
        self.withdrawal_id = withdrawal_id

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        data = load_points_data()
        withdrawal = next((w for w in data['withdrawals'] if w['id'] == self.withdrawal_id), None)
        if not withdrawal:
            return await interaction.followup.send(embed=embed_error('エラー', '出金申請が見つかりません'), ephemeral=True)
        withdrawal['paypay_link'] = self.paypay_link.value
        withdrawal['status'] = 'approved'
        withdrawal['completed_at'] = datetime.now().isoformat()
        save_points_data(data)
        user_id = int(withdrawal['user_id'])
        update_user_balance(user_id, -withdrawal['amount'])
        add_transaction(user_id, -withdrawal['amount'], 'withdrawal')
        try:
            user = await interaction.client.fetch_user(user_id)
            embed = embed_success('出金申請承認')
            embed.add_field(name='出金額', value=f"{withdrawal['amount']}ポイント", inline=False)
            embed.add_field(name='PayPayリンク', value=f'```\n{self.paypay_link.value}\n```', inline=False)
            embed.set_footer(text='上のリンクからPayPay残高を受け取ってください')
            await user.send(embed=embed)
        except:
            pass
        embed = embed_success('承認完了')
        embed.add_field(name='ユーザー', value=f'<@{user_id}>', inline=False)
        embed.add_field(name='金額', value=f"{withdrawal['amount']}ポイント", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

class PointsCog(commands.Cog):

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name='points_panel', description='ポイントパネルを表示')
    async def points_panel(self, interaction: discord.Interaction):
        embed = embed_info('ポイント管理パネル')
        embed.add_field(name='残高確認', value='現在のポイント残高を表示', inline=False)
        embed.add_field(name='取引履歴', value='最新20件の取引を表示', inline=False)
        embed.add_field(name='お得になった額', value='ポイント割引で節約した総額', inline=False)
        embed.add_field(name='出金申請', value='ポイントを現金化（月1回、1000P以上）', inline=False)
        view = PersistentPointsPanelView()
        await interaction.response.send_message(embed=embed, view=view)

    @app_commands.command(name='points_check', description='ユーザーのポイントを確認（管理者のみ）')
    @app_commands.describe(user='確認するユーザー')
    async def points_check(self, interaction: discord.Interaction, user: discord.User):
        if interaction.user.id != self.bot.owner_id:
            from Cogs.admin_vending import load_admin_users
            admin_users = load_admin_users()
            if interaction.user.id not in admin_users:
                return await interaction.response.send_message(embed=embed_error('権限がありません', '管理者のみ'), ephemeral=True)
        balance = get_user_balance(user.id)
        embed = embed_info(f'{user.name}のポイント')
        embed.add_field(name='残高', value=f'{balance}ポイント', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name='points_add', description='ユーザーにポイントを加算（管理者のみ）')
    @app_commands.describe(user='対象ユーザー', amount='加算するポイント')
    async def points_add(self, interaction: discord.Interaction, user: discord.User, amount: float):
        if interaction.user.id != self.bot.owner_id:
            from Cogs.admin_vending import load_admin_users
            admin_users = load_admin_users()
            if interaction.user.id not in admin_users:
                return await interaction.response.send_message(embed=embed_error('権限がありません', '管理者のみ'), ephemeral=True)
        amount = round(amount, 1)
        update_user_balance(user.id, amount)
        add_transaction(user.id, amount, 'admin_add', interaction.user.id)
        embed = embed_success('ポイント加算完了')
        embed.add_field(name='ユーザー', value=f'{user.mention}', inline=False)
        embed.add_field(name='加算額', value=f'{amount}ポイント', inline=False)
        embed.add_field(name='新残高', value=f'{get_user_balance(user.id)}ポイント', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name='points_sub', description='ユーザーからポイントを減算（管理者のみ）')
    @app_commands.describe(user='対象ユーザー', amount='減算するポイント')
    async def points_sub(self, interaction: discord.Interaction, user: discord.User, amount: float):
        if interaction.user.id != self.bot.owner_id:
            from Cogs.admin_vending import load_admin_users
            admin_users = load_admin_users()
            if interaction.user.id not in admin_users:
                return await interaction.response.send_message(embed=embed_error('権限がありません', '管理者のみ'), ephemeral=True)
        amount = round(amount, 1)
        balance = get_user_balance(user.id)
        if balance < amount:
            return await interaction.response.send_message(embed=embed_error('エラー', f'ポイントが不足しています\n残高: {balance}P'), ephemeral=True)
        update_user_balance(user.id, -amount)
        add_transaction(user.id, -amount, 'admin_sub', interaction.user.id)
        embed = embed_success('ポイント減算完了')
        embed.add_field(name='ユーザー', value=f'{user.mention}', inline=False)
        embed.add_field(name='減算額', value=f'{amount}ポイント', inline=False)
        embed.add_field(name='新残高', value=f'{get_user_balance(user.id)}ポイント', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name='set_withdrawal_channel', description='出金申請チャンネルを設定（管理者のみ）')
    @app_commands.describe(channel='出金申請を通知するチャンネル')
    async def set_withdrawal_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        if interaction.user.id != self.bot.owner_id:
            return await interaction.response.send_message(embed=embed_error('権限がありません', 'オーナーのみ'), ephemeral=True)
        config = load_config()
        config['withdrawal_channel_id'] = channel.id
        save_config(config)
        embed = embed_success('出金申請チャンネル設定')
        embed.add_field(name='チャンネル', value=channel.mention, inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(PointsCog(bot))
