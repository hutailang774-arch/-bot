import discord
from discord import app_commands, ui
from discord.ext import commands
import json
import os
from Cogs.utils import load_items, is_allowed
from Cogs.nyanko_editor import CloudEditor
ADMIN_USERS_FILE = 'admin_users.json'

def load_admin_users():
    if os.path.exists(ADMIN_USERS_FILE):
        with open(ADMIN_USERS_FILE, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except:
                return []
    return []

def save_admin_users(data):
    with open(ADMIN_USERS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def embed_success(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=3066993)

def embed_error(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=16711680)

def embed_info(title: str, description: str='') -> discord.Embed:
    return discord.Embed(title=title, description=description, color=3447003)

class ItemSelectDropdown(ui.Select):

    def __init__(self, items, all_items, user, guild, bot, offset=0, label_suffix=''):
        self.all_items = all_items
        self.user = user
        self.guild = guild
        self.bot = bot
        self.offset = offset
        options = [discord.SelectOption(label=f"{item['name']}", value=str(offset + i), description='価格: 無料') for i, item in enumerate(items)]
        super().__init__(placeholder=f'アイテムを選択{label_suffix}', min_values=1, max_values=min(25, len(items)), options=options)

    async def callback(self, interaction: discord.Interaction):
        selected_items = []
        for idx in self.values:
            item = self.all_items[int(idx)]
            selected_items.append({'name': item['name'], 'price': 0, 'quantity': 1, 'subtotal': 0})
        embed = embed_info('確認')
        items_text = '\n'.join([f"{item['name']}" for item in selected_items])
        embed.add_field(name='アイテム', value=items_text, inline=False)
        embed.add_field(name='費用', value='無料', inline=False)
        view = ui.View()

        async def confirm_cb(it):
            await it.response.send_modal(FreeModal(selected_items, self.user, self.guild, self.bot))
        btn = ui.Button(label='実行', style=discord.ButtonStyle.success)
        btn.callback = confirm_cb
        view.add_item(btn)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class ItemSelectView(ui.View):

    def __init__(self, all_items, user, guild, bot):
        super().__init__()
        mid = len(all_items) // 2
        first_half = all_items[:mid]
        second_half = all_items[mid:]
        self.add_item(ItemSelectDropdown(first_half, all_items, user, guild, bot, offset=0, label_suffix='[1/2]'))
        self.add_item(ItemSelectDropdown(second_half, all_items, user, guild, bot, offset=mid, label_suffix='[2/2]'))

class FreeModal(ui.Modal, title='引継ぎコード'):
    transfer_code = ui.TextInput(label='引継ぎコード', placeholder='引継ぎコード', required=True)
    pin = ui.TextInput(label='PIN', placeholder='PIN', required=True)

    def __init__(self, selected_items, user, guild, bot):
        super().__init__()
        self.selected_items = selected_items
        self.user = user
        self.guild = guild
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            await interaction.followup.send(embed=embed_info('処理中', 'セーブをダウンロード中...'), ephemeral=True)
            editor = CloudEditor(self.transfer_code.value, self.pin.value, self.user, self.guild.id, modifications=self.selected_items)
            if not editor.download_save():
                return await interaction.followup.send(embed=embed_error('ダウンロード失敗', '無効なコードまたはPIN'), ephemeral=True)
            if not editor.apply_modifications():
                return await interaction.followup.send(embed=embed_error('修正失敗', editor.last_error), ephemeral=True)
            new_code, new_pin = editor.upload_save()
            if new_code and new_pin:
                items_text = '\n'.join([f"{item['name']}" for item in self.selected_items])
                dm_embed = embed_success('サービス完了')
                dm_embed.add_field(name='アイテム', value=items_text, inline=False)
                dm_embed.add_field(name='引継ぎコード', value=f'```\n{new_code}\n```', inline=False)
                dm_embed.add_field(name='PIN', value=f'```\n{new_pin}\n```', inline=False)
                try:
                    await self.user.send(embed=dm_embed)
                except:
                    pass
                await interaction.followup.send(embed=embed_success('完了', 'コードはDMで送信されました'), ephemeral=True)
            else:
                await interaction.followup.send(embed=embed_error('アップロード失敗', editor.last_error), ephemeral=True)
        except Exception as e:
            await interaction.followup.send(embed=embed_error('エラー', f'```\n{str(e)}\n```'), ephemeral=True)

class AdminVendingCog(commands.Cog):

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name='admin_add', description='管理者を追加（オーナーのみ）')
    async def add_admin(self, interaction: discord.Interaction, user: discord.User):
        if interaction.user.id != self.bot.owner_id:
            return await interaction.response.send_message(embed=embed_error('権限がありません'), ephemeral=True)
        admin_users = load_admin_users()
        if user.id in admin_users:
            return await interaction.response.send_message(embed=embed_error('既に管理者です', f'{user.mention} は既に管理者です'), ephemeral=True)
        admin_users.append(user.id)
        save_admin_users(admin_users)
        await interaction.response.send_message(embed=embed_success('管理者が追加されました', f'{user.mention} を管理者に追加しました'), ephemeral=True)

    @app_commands.command(name='admin_remove', description='管理者を削除（オーナーのみ）')
    async def remove_admin(self, interaction: discord.Interaction, user: discord.User):
        if interaction.user.id != self.bot.owner_id:
            return await interaction.response.send_message(embed=embed_error('権限がありません'), ephemeral=True)
        admin_users = load_admin_users()
        if user.id not in admin_users:
            return await interaction.response.send_message(embed=embed_error('管理者ではありません', f'{user.mention} は管理者ではありません'), ephemeral=True)
        admin_users.remove(user.id)
        save_admin_users(admin_users)
        await interaction.response.send_message(embed=embed_success('管理者が削除されました', f'{user.mention} を管理者から削除しました'), ephemeral=True)

    @app_commands.command(name='test_vending', description='無料サービス（管理者のみ）')
    async def test_vending(self, interaction: discord.Interaction):
        admin_users = load_admin_users()
        if interaction.user.id != self.bot.owner_id and interaction.user.id not in admin_users:
            return await interaction.response.send_message(embed=embed_error('権限がありません', '管理者のみ'), ephemeral=True)
        items = load_items()
        all_items = items['menu1'] + items['menu2']
        embed = embed_info('無料サービス')
        menu1_lines = '\n'.join([f"{item['name']}" for item in items['menu1']])
        menu2_lines = '\n'.join([f"{item['name']}" for item in items['menu2']])
        if menu1_lines:
            embed.add_field(name='メニュー1', value=f'```\n{menu1_lines}\n```', inline=False)
        if menu2_lines:
            embed.add_field(name='メニュー2', value=f'```\n{menu2_lines}\n```', inline=False)
        embed.set_footer(text='支払い不要 ※ 管理者のみ')
        view = ItemSelectView(all_items, interaction.user, interaction.guild, self.bot)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

async def setup(bot):
    await bot.add_cog(AdminVendingCog(bot))
