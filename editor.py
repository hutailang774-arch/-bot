import base64
import contextlib
import io
import os
from pathlib import Path

class EditError(Exception):
    pass

def required(value, label):
    if value is None or (isinstance(value, (list, dict, tuple)) and (not value)):
        raise EditError(f'{label}のゲームデータを取得できません。')
    return value

def clear_tree(node):
    count = 0
    if isinstance(node, dict):
        return sum((clear_tree(child) for child in node.values()))
    if isinstance(node, (list, tuple)):
        return sum((clear_tree(child) for child in node))
    if hasattr(node, 'stages'):
        for index, stage in enumerate(node.stages):
            if hasattr(node, 'clear_stage'):
                node.clear_stage(index, 1)
            elif hasattr(stage, 'clear_stage'):
                stage.clear_stage(1)
            else:
                raise EditError('未対応のステージ形式です。')
            count += 1
        for field in ('progress', 'clear_progress', 'current_stage'):
            if hasattr(node, field):
                setattr(node, field, len(node.stages))
        if hasattr(node, 'unlock_state'):
            node.unlock_state = 3
    elif hasattr(node, 'chapters'):
        count += clear_tree(node.chapters)
    return count

def apply(save, rows, core):
    for row in rows:
        op, value = (row['operation'], row['value'])
        if op in {'catfood', 'xp', 'np', 'normal_tickets', 'rare_tickets', 'platinum_tickets', 'legend_tickets', 'leadership', 'platinum_shards', 'hundred_million_ticket'}:
            if not hasattr(save, op):
                raise EditError(f"{row['name']}はこのセーブ形式に未対応です。")
            setattr(save, op, value)
        elif op in {'catseyes', 'catamins', 'lucky_tickets', 'treasure_chests'}:
            old = required(getattr(save, op), row['name'])
            setattr(save, op, [value] * len(old))
        elif op == 'battle':
            for item in required(save.battle_items.items, row['name']):
                item.amount = value
        elif op == 'materials':
            for material in required(save.ototo.base_materials.materials, row['name']):
                material.amount = value
        elif op in {'fruit', 'stones'}:
            names = required(core.Matatabi(save).get_names(), row['name'])
            indices = [i for i, name in enumerate(names) if name and i < len(save.catfruit) and (any((word in name for word in ('獣石', '獣結晶'))) if op == 'stones' else 'マタタビ' in name)]
            required(indices, row['name'])
            for i in indices:
                save.catfruit[i] = value
        elif op == 'orbs':
            from bcsfe.core.game.catbase.talent_orbs import OrbInfoList
            info = required(OrbInfoList.create(save), row['name'])
            for orb in required(info.orb_info_list, row['name']):
                save.talent_orbs.set_orb(orb.raw_orb_info.orb_id, value)
        elif op in {'story', 'treasure'}:
            for chapter in required(save.story.get_real_chapters(), row['name']):
                for i, stage in enumerate(chapter.stages):
                    if op == 'treasure':
                        stage.set_treasure(value)
                    else:
                        chapter.clear_stage(i, 1)
        elif op == 'outbreaks':
            chapters = required(save.outbreaks.chapters, row['name'])
            if not any((chapter.outbreaks for chapter in chapters.values())):
                raise EditError('ゾンビステージのデータがありません。')
            for chapter in chapters.values():
                for outbreak in chapter.outbreaks.values():
                    outbreak.cleared = True
        elif op in {'aku', 'legends', 'uncanny', 'zero_legends', 'events', 'tower'}:
            target = {'legends': 'event_stages', 'events': 'event_stages'}.get(op, op)
            node = getattr(save, target)
            if op == 'legends':
                node = required(node.chapters, row['name'])[0]
            elif op == 'events':
                node = required(node.chapters, row['name'])[1:]
            if clear_tree(node) == 0:
                raise EditError(f"{row['name']}のステージデータがありません。")
        elif op.startswith('endless_'):
            targets = {'endless_all': ('ネコボン', 'ニャンピュータ', 'スニャイパー'), 'endless_bon': ('ネコボン',), 'endless_cpu': ('ニャンピュータ',), 'endless_sniper': ('スニャイパー',)}[op]
            names = required(save.battle_items.get_names(save), row['name'])
            ids = []
            for target in targets:
                matches = [i for i, name in enumerate(names) if target in name]
                if len(matches) != 1:
                    raise EditError(f'{target}のデータを特定できません。')
                ids.extend(matches)
            for index in ids:
                save.battle_items.items[index].endless_item.set_duration_mins(value, 1)
        elif op == 'rank_unclaimed':
            for reward in required(save.user_rank_rewards.rewards, row['name']):
                reward.claimed = False
        elif op == 'gamatoto':
            data = core.core_data.get_gamatoto_levels(save)
            level = required(data.get_max_level(), row['name'])
            save.gamatoto.xp = required(data.get_xp_from_level(level), row['name'])
        elif op == 'helpers':
            from bcsfe.core.game.gamoto.gamatoto import GamatotoMembersName, Helpers, Helper
            members = required(GamatotoMembersName(save).members, row['name'])
            rarity = max((member.rarity for member in members))
            ids = required([member.member_id for member in members if member.rarity == rarity], row['name'])
            capacity = required(core.core_data.get_gamatoto_levels(save).get_total_helpers(), row['name'])
            save.gamatoto.helpers = Helpers([Helper(ids[i % len(ids)]) for i in range(capacity)])
        elif op == 'cannons':
            from bcsfe.core.game.gamoto.ototo import CastleRecipeUnlock
            recipes = CastleRecipeUnlock(save)
            cannons = required(required(save.ototo.cannons, row['name']).cannons, row['name'])
            for cannon_id, cannon in cannons.items():
                if cannon_id == 0:
                    continue
                cannon.development = 3
                cannon.levels = [required(recipes.get_max_level(cannon_id, part), row['name']) for part in range(3)]
        elif op == 'shrine':
            data = core.core_data.get_cat_shrine_levels(save)
            save.cat_shrine.xp_offering = required(data.get_max_xp(), row['name'])
        elif op == 'facilities':
            abilities = required(core.core_data.get_ability_data(save).ability_data, row['name'])
            skills = required(save.special_skills.get_valid_skills(), row['name'])
            for index, skill in enumerate(skills):
                if index >= len(abilities):
                    raise EditError('施設の上限データが一致しません。')
                ability = abilities[index]
                save.special_skills.set_upgrade(index, core.Upgrade(ability.max_plus_level, max(0, ability.max_base_level - 1)))
        elif op == 'gold':
            save.officer_pass.gold_pass.get_gold_pass(core.NyankoClub.get_random_officer_id(), value, save)
        elif op in {'officer_id', 'renewals', 'playtime'}:
            if op == 'playtime':
                save.officer_pass.play_time = value * 3600
            else:
                setattr(save.officer_pass.gold_pass, 'officer_id' if op == 'officer_id' else 'total_renewal_times', value)
        elif op == 'backup':
            pass
        elif op.startswith('unlock_') or op in {'levels', 'plus', 'forms', 'talents', 'ultra_talents', 'remove_invalid'}:
            cats = required(save.cats.get_cats_obtainable(save), row['name'])
            if op.startswith('unlock_'):
                if op != 'unlock_all':
                    rarity = int(op.split('_')[1])
                    ids = {cat.id for cat in save.cats.get_cats_rarity(save, rarity)}
                    cats = [cat for cat in cats if cat.id in ids]
                for cat in cats:
                    cat.unlock(save)
            elif op == 'remove_invalid':
                valid = {cat.id for cat in cats}
                for cat in save.cats.cats:
                    if cat.id not in valid and cat.unlocked:
                        cat.remove(reset=True, save_file=save)
            elif op in {'levels', 'plus'}:
                unitbuy = save.cats.read_unitbuy(save)
                for cat in cats:
                    data = required(unitbuy.get_unit_buy(cat.id), row['name'])
                    if op == 'levels':
                        cat.upgrade.base = max(0, data.max_upgrade_level_catseye - 1)
                        cat.max_upgrade_level.base = max(cat.max_upgrade_level.base, cat.upgrade.base)
                    else:
                        cat.upgrade.plus = data.max_plus_upgrade_level
                        cat.max_upgrade_level.plus = max(cat.max_upgrade_level.plus, cat.upgrade.plus)
            elif op == 'forms':
                save.cats.fourth_form_cats(save, cats)
            else:
                data = required(save.cats.read_talent_data(save), row['name'])
                for cat in cats:
                    skills = data.get_cat_skill(cat.id)
                    if skills is None:
                        continue
                    for skill in skills.skills:
                        if op == 'talents' and skill.limit > 0:
                            continue
                        talent = data.get_talent_from_cat_skill(cat, skill.ability_id)
                        if talent is not None:
                            talent.level = max(1, skill.max_lv)
        else:
            raise EditError(f"未対応メニュー: {row['name']}")

class Editor:

    def __init__(self, store):
        self.store = store
        self.core = None

    def initialize(self):
        from bcsfe import core
        if self.core is None:
            core.core_data.init_data()
            self.core = core
        return core

    def run(self, order):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            core = self.initialize()
            if order['state'] == 'paid':
                handler, _ = core.ServerHandler.from_codes(order['transfer'], order['pin'], core.CountryCode('jp'), core.GameVersion.from_string(os.getenv('GAME_VERSION', '15.2.1')), print=False, save_backup=False)
                if handler is None:
                    raise EditError('引継ぎコード・認証番号、またはゲーム側の応答を確認してください。')
                original = handler.save_file.to_data().to_bytes()
                order = self.store.order(order['id'], state='downloaded', original=base64.b64encode(original).decode())
            if order['state'] == 'downloaded':
                save = core.SaveFile(core.Data(base64.b64decode(order['original'])), cc=core.CountryCode('jp'))
                apply(save, order['items'], core)
                encoded = base64.b64encode(save.to_data().to_bytes()).decode()
                order = self.store.order(order['id'], state='prepared', prepared=encoded)
            if order['state'] == 'prepared':
                save = core.SaveFile(core.Data(base64.b64decode(order['prepared'])), cc=core.CountryCode('jp'))
                self.store.order(order['id'], state='uploading')
                codes = core.ServerHandler(save, print=False).get_codes(tries=1)
                if codes is None:
                    raise EditError('アップロード結果を確認できません。再課金せず管理者が確認します。')
                order = self.store.order(order['id'], state='completed', result_transfer=codes[0], result_pin=codes[1])
            return order
