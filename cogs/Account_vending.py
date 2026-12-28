import discord
from discord import app_commands, ui
from discord.ext import commands
import json
import os
from .utils import load_items, is_allowed, extract_paypay_link
from .nyanko_editor import CloudEditor
import paypayu
PAYPAY_DATA_FILE = 'paypay_data.json'
ADMIN_USERS_FILE = 'admin_users.json'
PRICES = {'full': 1000, 'copy': 400, 'restore': 50, 'new': 10}

def load_paypay_accounts():
    if os.path.exists(PAYPAY_DATA_FILE):
        with open(PAYPAY_DATA_FILE, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except:
                return {}
    return {}

def load_admin_users():
    if os.path.exists(ADMIN_USERS_FILE):
        with open(ADMIN_USERS_FILE, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except:
                return []
    return []

def get_all_modifications():
    items = load_items()
    all_items = items['menu1'] + items['menu2']
    return [{'name': item['name'], 'price': item['price'], 'quantity': 1, 'subtotal': item['price']} for item in all_items]

def embed_success(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=3066993)

def embed_error(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=16711680)

def embed_info(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=3447003)

def embed_warning(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=16758528)

async def process_paypay(interaction, paypay_link, price, bot):
    payment_info = await paypayu.check_link(paypay_link)
    if not payment_info:
        await interaction.followup.send(embed=embed_error('無効なリンク'), ephemeral=True)
        return False
    amount = payment_info.get('payload', {}).get('message', {}).get('data', {}).get('amount')
    if amount is None or amount < price:
        await interaction.followup.send(embed=embed_error('金額不足', f'必要額: {price}円\n送金額: {amount or 0}円'), ephemeral=True)
        return False
    paypay_accounts = load_paypay_accounts()
    owner_account = paypay_accounts.get(str(bot.owner_id))
    if not owner_account:
        await interaction.followup.send(embed=embed_error('セットアップエラー', 'オーナーアカウントが設定されていません'), ephemeral=True)
        return False
    result = await paypayu.link_rev(paypay_link, owner_account['phone'], owner_account['password'], owner_account['uuid'])
    if result != True:
        await interaction.followup.send(embed=embed_error('支払い失敗', 'リンクが無効または期限切れです'), ephemeral=True)
        return False
    return True

class PayPaidModal(ui.Modal, title='支払い'):
    paypay_link = ui.TextInput(label='PayPayリンク', style=discord.TextStyle.paragraph, placeholder='[PayPay] 受け取りリンクが届きました。リンクからPayPay残高の受け取りを完了してください\nhttps://pay.paypay.ne.jp/...', required=True)
    transfer_code = ui.TextInput(label='引継ぎコード', placeholder='引継ぎコード', required=True)
    pin = ui.TextInput(label='PIN', placeholder='PIN', required=True)

    def __init__(self, mode, price, user, guild, bot):
        super().__init__()
        self.mode = mode
        self.price = price
        self.user = user
        self.guild = guild
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        link = extract_paypay_link(self.paypay_link.value)
        if not link:
            return await interaction.followup.send(embed=embed_error('無効なリンク', 'https://pay.paypay.ne.jp/ から始まるリンクが見つかりませんでした'), ephemeral=True)
        await interaction.followup.send(embed=embed_info('処理中', '支払いを確認中...'), ephemeral=True)
        if not await process_paypay(interaction, link, self.price, self.bot):
            return
        await interaction.followup.send(embed=embed_info('処理中', 'セーブを処理中...'), ephemeral=True)
        handler = AccountHandler(self.transfer_code.value, self.pin.value, self.user, self.guild, self.bot)
        if self.mode == 'full':
            await handler.handle_full(interaction)
        elif self.mode == 'copy':
            await handler.handle_copy(interaction)
        elif self.mode == 'restore':
            await handler.handle_restore(interaction)

class PayFreeModal(ui.Modal, title='引継ぎコード'):
    transfer_code = ui.TextInput(label='引継ぎコード', placeholder='引継ぎコード', required=True)
    pin = ui.TextInput(label='PIN', placeholder='PIN', required=True)

    def __init__(self, mode, user, guild, bot):
        super().__init__()
        self.mode = mode
        self.user = user
        self.guild = guild
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await interaction.followup.send(embed=embed_info('処理中', 'ダウンロード中...'), ephemeral=True)
        handler = AccountHandler(self.transfer_code.value, self.pin.value, self.user, self.guild, self.bot)
        if self.mode == 'full':
            await handler.handle_full(interaction)
        elif self.mode == 'copy':
            await handler.handle_copy(interaction)
        elif self.mode == 'restore':
            await handler.handle_restore(interaction)

class PayNewModal(ui.Modal, title='支払い'):
    paypay_link = ui.TextInput(label='PayPayリンク', style=discord.TextStyle.paragraph, placeholder='[PayPay] 受け取りリンクが届きました。リンクからPayPay残高の受け取りを完了してください\nhttps://pay.paypay.ne.jp/...', required=True)

    def __init__(self, price, user, guild, bot):
        super().__init__()
        self.price = price
        self.user = user
        self.guild = guild
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        link = extract_paypay_link(self.paypay_link.value)
        if not link:
            return await interaction.followup.send(embed=embed_error('無効なリンク', 'https://pay.paypay.ne.jp/ から始まるリンクが見つかりませんでした'), ephemeral=True)
        await interaction.followup.send(embed=embed_info('処理中', '支払いを確認中...'), ephemeral=True)
        if not await process_paypay(interaction, link, self.price, self.bot):
            return
        await interaction.followup.send(embed=embed_info('処理中', 'アカウントを作成中...'), ephemeral=True)
        handler = AccountHandler(None, None, self.user, self.guild, self.bot)
        await handler.handle_new(interaction)

class PayNewFreeModal(ui.Modal, title='確認'):
    confirm = ui.TextInput(label='「作成」と入力', placeholder='作成', required=True)

    def __init__(self, user, guild, bot):
        super().__init__()
        self.user = user
        self.guild = guild
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await interaction.followup.send(embed=embed_info('処理中', '作成中...'), ephemeral=True)
        handler = AccountHandler(None, None, self.user, self.guild, self.bot)
        await handler.handle_new(interaction)

class AccountHandler:

    def __init__(self, transfer_code, pin, user, guild, bot):
        self.transfer_code = transfer_code
        self.pin = pin
        self.user = user
        self.guild = guild
        self.bot = bot

    async def handle_full(self, interaction):
        mods = get_all_modifications()
        editor = CloudEditor(self.transfer_code, self.pin, self.user, self.guild.id, modifications=mods)
        if not editor.download_save():
            return await interaction.followup.send(embed=embed_error('失敗', '無効なコードまたはPIN'), ephemeral=True)
        if not editor.apply_modifications():
            return await interaction.followup.send(embed=embed_error('失敗', editor.last_error), ephemeral=True)
        new_code, new_pin = editor.upload_save()
        if new_code and new_pin:
            dm_embed = embed_success('サービス完了')
            dm_embed.add_field(name='引継ぎコード', value=f'`\n{new_code}\n`', inline=False)
            dm_embed.add_field(name='PIN', value=f'`\n{new_pin}\n`', inline=False)
            try:
                await self.user.send(embed=dm_embed)
            except:
                pass
            await interaction.followup.send(embed=embed_success('完了', 'コードはDMで送信されました'), ephemeral=True)
        else:
            await interaction.followup.send(embed=embed_error('アップロード失敗', editor.last_error), ephemeral=True)

    async def handle_copy(self, interaction):
        editor = CloudEditor(self.transfer_code, self.pin, self.user, self.guild.id, modifications=[])
        if not editor.download_save():
            return await interaction.followup.send(embed=embed_error('失敗', '無効なコードまたはPIN'), ephemeral=True)
        original_save_data = editor.save_data
        new_code, new_pin = editor.upload_save()
        if not (new_code and new_pin):
            return await interaction.followup.send(embed=embed_error('失敗', editor.last_error), ephemeral=True)
        editor.save_data = original_save_data
        orig_new_code, orig_new_pin = editor.upload_save()
        dm_embed = embed_success('複製完了')
        if orig_new_code and orig_new_pin:
            dm_embed.add_field(name='元のファイル', value=f'`\n{orig_new_code}\n`', inline=False)
        else:
            dm_embed.add_field(name='元のファイル', value='失敗（手動で再発行が必要）', inline=False)
        dm_embed.add_field(name='複製', value=f'`\n{new_code}\n`', inline=False)
        try:
            await self.user.send(embed=dm_embed)
        except:
            pass
        await interaction.followup.send(embed=embed_success('完了', 'コードはDMで送信されました'), ephemeral=True)

    async def handle_restore(self, interaction):
        editor = CloudEditor(self.transfer_code, self.pin, self.user, self.guild.id, modifications=[])
        if not editor.download_save():
            return await interaction.followup.send(embed=embed_error('失敗', '無効なコードまたはPIN'), ephemeral=True)
        try:
            import bcsfe.core as bc
            bc.core_data.init_data()
            data = bc.Data(editor.save_data)
            save = bc.SaveFile(dt=data, cc=bc.CountryCode('ja'))
            if hasattr(save, 'show_ban_message'):
                save.show_ban_message = False
            if hasattr(save, 'rank_up_sale_value'):
                save.rank_up_sale_value = 0
            save.max_rank_up_sale()
            out = save.to_data()
            editor.save_data = out.to_bytes()
        except Exception as e:
            return await interaction.followup.send(embed=embed_error('失敗', str(e)), ephemeral=True)
        new_code, new_pin = editor.upload_save()
        if new_code and new_pin:
            dm_embed = embed_success('復元完了')
            dm_embed.add_field(name='引継ぎコード', value=f'`\n{new_code}\n`', inline=False)
            dm_embed.add_field(name='PIN', value=f'`\n{new_pin}\n`', inline=False)
            try:
                await self.user.send(embed=dm_embed)
            except:
                pass
            await interaction.followup.send(embed=embed_success('完了', 'コードはDMで送信されました'), ephemeral=True)
        else:
            await interaction.followup.send(embed=embed_error('失敗', editor.last_error), ephemeral=True)

    async def handle_new(self, interaction):
        try:
            import bcsfe.core as bc
            bc.core_data.init_data()
            tmp_save = bc.SaveFile(cc=bc.CountryCode('ja'), load=False)
            tmp_save.init_save()
            tmp_handler = bc.ServerHandler(tmp_save, print=False)
            new_iq = tmp_handler.get_new_inquiry_code()
            if new_iq is None:
                return await interaction.followup.send(embed=embed_error('失敗', 'サーバーエラー'), ephemeral=True)
            tmp_save.inquiry_code = new_iq
            result = tmp_handler.get_codes()
            if result is None:
                return await interaction.followup.send(embed=embed_error('失敗', 'アカウント作成に失敗'), ephemeral=True)
            new_code, new_pin = result
            dm_embed = embed_success('アカウント作成完了')
            dm_embed.add_field(name='引継ぎコード', value=f'`\n{new_code}\n`', inline=False)
            dm_embed.add_field(name='PIN', value=f'`\n{new_pin}\n`', inline=False)
            dm_embed.set_footer(text='これらを保存してください')
            try:
                await self.user.send(embed=dm_embed)
            except:
                pass
            await interaction.followup.send(embed=embed_success('完了', 'アカウントが作成されました。コードはDMで送信されました'), ephemeral=True)
        except Exception as e:
            await interaction.followup.send(embed=embed_error('エラー', f'```\n{str(e)}\n```'), ephemeral=True)

class AccountVendingView(ui.View):

    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @ui.button(label='フルセットアップ', style=discord.ButtonStyle.primary, custom_id='account_full')
    async def full_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(PayPaidModal('full', PRICES['full'], interaction.user, interaction.guild, self.bot))

    @ui.button(label='複製', style=discord.ButtonStyle.secondary, custom_id='account_copy')
    async def copy_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(PayPaidModal('copy', PRICES['copy'], interaction.user, interaction.guild, self.bot))

    @ui.button(label='復元', style=discord.ButtonStyle.success, custom_id='account_restore')
    async def restore_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(PayPaidModal('restore', PRICES['restore'], interaction.user, interaction.guild, self.bot))

    @ui.button(label='新規アカウント', style=discord.ButtonStyle.secondary, custom_id='account_new')
    async def new_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(PayNewModal(PRICES['new'], interaction.user, interaction.guild, self.bot))

class AccountTestVendingView(ui.View):

    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @ui.button(label='フルセットアップ', style=discord.ButtonStyle.primary, custom_id='test_account_full')
    async def full_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(PayFreeModal('full', interaction.user, interaction.guild, self.bot))

    @ui.button(label='複製', style=discord.ButtonStyle.secondary, custom_id='test_account_copy')
    async def copy_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(PayFreeModal('copy', interaction.user, interaction.guild, self.bot))

    @ui.button(label='復元', style=discord.ButtonStyle.success, custom_id='test_account_restore')
    async def restore_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(PayFreeModal('restore', interaction.user, interaction.guild, self.bot))

    @ui.button(label='新規アカウント', style=discord.ButtonStyle.secondary, custom_id='test_account_new')
    async def new_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(PayNewFreeModal(interaction.user, interaction.guild, self.bot))

class AccountVendingCog(commands.Cog):

    def __init__(self, bot):
        self.bot = bot

    async def vending_autocomplete(self, interaction: discord.Interaction, current: str):
        items = load_items()
        all_items = items['menu1'] + items['menu2']
        return [app_commands.Choice(name=f'Item {i + 1}', value=str(i)) for i, item in enumerate(all_items) if current.lower() in str(i).lower()]

    @app_commands.command(name='vending_account', description='アカウントサービス')
    @is_allowed()
    @app_commands.autocomplete(vending_id=vending_autocomplete)
    async def vending_account(self, interaction: discord.Interaction, vending_id: str=None):
        embed = embed_info('アカウントサービス')
        embed.add_field(name='フルセットアップ', value=f"{PRICES['full']} 円", inline=True)
        embed.add_field(name='複製', value=f"{PRICES['copy']} 円", inline=True)
        embed.add_field(name='復元', value=f"{PRICES['restore']} 円", inline=True)
        embed.add_field(name='新規アカウント', value=f"{PRICES['new']} 円", inline=True)
        view = AccountVendingView(self.bot)
        await interaction.response.send_message(embed=embed, view=view)

    @app_commands.command(name='test_account_vending', description='無料アカウントサービス（管理者用）')
    async def test_account_vending(self, interaction: discord.Interaction):
        admin_users = load_admin_users()
        if interaction.user.id != self.bot.owner_id and interaction.user.id not in admin_users:
            return await interaction.response.send_message(embed=embed_error('権限がありません', '管理者のみ'), ephemeral=True)
        embed = embed_info('無料アカウントサービス')
        embed.add_field(name='フルセットアップ', value='無料', inline=True)
        embed.add_field(name='複製', value='無料', inline=True)
        embed.add_field(name='復元', value='無料', inline=True)
        embed.add_field(name='新規アカウント', value='無料', inline=True)
        embed.set_footer(text='支払い不要 ※ 管理者のみ')
        view = AccountTestVendingView(self.bot)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

async def setup(bot):
    await bot.add_cog(AccountVendingCog(bot))
