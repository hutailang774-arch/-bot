import datetime
import time
import discord

class AutoVouch:

    def __init__(self, bot, store):
        self.bot, self.store = (bot, store)

    async def send(self, order):
        row = self.store.read('orders.json').get(order['id'])
        if not row or row['state'] != 'completed' or row.get('vouch_sent'):
            return
        config = self.store.read('auto_vouch.json').get(f"{row['guild']}:{row['seller']}")
        if not config or not config.get('enabled') or row.get('completed_at', row.get('created', 0)) < config['since']:
            return
        channel_id = row.get('vouch_channel') or config['channel']
        channel = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)
        if not isinstance(channel, discord.TextChannel) or channel.guild.id != row['guild']:
            return
        marker = f"注文番号: {row['id']}"
        if row.get('vouch_attempt'):
            after = datetime.datetime.fromtimestamp(row['vouch_attempt'] - 5, datetime.timezone.utc)
            async for message in channel.history(limit=None, after=after):
                if message.author.id == self.bot.user.id and any((embed.footer.text == marker for embed in message.embeds)):
                    self.store.order(row['id'], vouch_sent=True, vouch_message=message.id)
                    return
        self.store.order(row['id'], vouch_channel=channel_id, vouch_attempt=row.get('vouch_attempt') or time.time())
        embed = discord.Embed(title='代行実績', description='購入された代行が完了しました。', color=discord.Color.green())
        embed.add_field(name='購入者', value=f"<@{row['buyer']}>", inline=False)
        chunk = ''
        for item in row['items']:
            text = discord.utils.escape_markdown(item['name'])
            if item.get('category') == 3:
                text += f"：{item['value']}"
            if len(chunk) + len(text) + 1 > 1000:
                embed.add_field(name='購入内容', value=chunk, inline=False)
                chunk = ''
            chunk += text + '\n'
        if chunk:
            embed.add_field(name='購入内容', value=chunk, inline=False)
        embed.add_field(name='金額', value=f"{row['total']:,}円", inline=False)
        embed.set_footer(text=marker)
        message = await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        self.store.order(row['id'], vouch_sent=True, vouch_message=message.id)
