from pathlib import Path
import json
CATEGORIES = ['① アイテム・ステージ系', '② システム・その他', '③ 全キャラ系', '④ 個数を指定するもの']

def defaults():
    groups = [[('猫缶 58000', 25, 'catfood', 58000), ('XP 99999999', 25, 'xp', 99999999), ('NP 9999', 25, 'np', 9999), ('にゃんこチケット 999', 40, 'normal_tickets', 999), ('レアチケット 999', 40, 'rare_tickets', 999), ('プラチナチケット 20', 40, 'platinum_tickets', 20), ('レジェンドチケット 10', 40, 'legend_tickets', 10), ('リーダーシップ 999', 40, 'leadership', 999), ('バトルアイテム全種 9999', 40, 'battle', 9999), ('キャッツアイ全種 999', 40, 'catseyes', 999), ('ネコビタン全種 999', 40, 'catamins', 999), ('城素材全種 999', 40, 'materials', 999), ('マタタビ全種 950', 40, 'fruit', 950), ('獣石全種 950', 40, 'stones', 950), ('本能玉全種 99', 130, 'orbs', 99), ('福引チケット全種 999', 50, 'lucky_tickets', 999), ('メインステージ全クリア', 90, 'story', 1), ('全お宝 金', 40, 'treasure', 3), ('メインゾンビステージ全クリア', 110, 'outbreaks', 1), ('魔界編全クリア', 140, 'aku', 1), ('レジェンド全クリア', 140, 'legends', 1), ('真レジェンド全クリア', 190, 'uncanny', 1), ('零レジェンド全クリア', 90, 'zero_legends', 1), ('イベントステージ全クリア', 190, 'events', 1), ('にゃんこ塔全クリア 全12塔', 120, 'tower', 1)], [('使い放題アイテム3種まとめて 180分', 30, 'endless_all', 180), ('ネコボン使い放題 180分', 30, 'endless_bon', 180), ('ニャンピュータ使い放題 180分', 30, 'endless_cpu', 180), ('スニャイパー使い放題 180分', 30, 'endless_sniper', 180), ('プラチナのかけら 99', 40, 'platinum_shards', 99), ('1億DL記念チケット 10', 40, 'hundred_million_ticket', 10), ('ふしぎな宝箱全種 999', 40, 'treasure_chests', 999), ('ユーザーランク報酬 全て未受取化', 15, 'rank_unclaimed', 1), ('ガマトトLv.Max', 80, 'gamatoto', 1), ('ガマトト助手全レジェンド化', 90, 'helpers', 1), ('オトート全城強化Lv.Max', 110, 'cannons', 1), ('にゃんこ神社Lv.Max', 70, 'shrine', 1), ('全施設Lv.Max', 70, 'facilities', 1), ('ゴールド会員化', 140, 'gold', 30), ('バックアップ登録', 290, 'backup', 1)], [('全キャラ解放', 140, 'unlock_all', 1), ('基本キャラ全解放', 60, 'unlock_0', 1), ('EXキャラ全解放', 60, 'unlock_1', 1), ('レアキャラ全解放', 80, 'unlock_2', 1), ('激レアキャラ全解放', 100, 'unlock_3', 1), ('超激レアキャラ全解放', 120, 'unlock_4', 1), ('伝説レアキャラ全解放', 120, 'unlock_5', 1), ('全キャラレベルMAX', 110, 'levels', 1), ('全キャラプラス値MAX', 110, 'plus', 1), ('全キャラ最大形態化', 100, 'forms', 1), ('全キャラ本能解放', 90, 'talents', 1), ('全キャラ超本能解放', 100, 'ultra_talents', 1), ('エラーキャラ削除', 50, 'remove_invalid', 1)]]
    limits = {'catfood': 58000, 'xp': 99999999, 'np': 9999, 'normal_tickets': 999, 'rare_tickets': 999, 'platinum_tickets': 999, 'legend_tickets': 999, 'leadership': 9999, 'battle': 9999, 'catamins': 999, 'catseyes': 999, 'materials': 999, 'fruit': 999, 'stones': 999, 'orbs': 999, 'lucky_tickets': 999, 'endless_all': 525600, 'platinum_shards': 999, 'hundred_million_ticket': 999, 'treasure_chests': 999, 'officer_id': 999999999, 'renewals': 999999, 'playtime': 596523}
    custom = [('猫缶 指定', 40, 'catfood'), ('XP 指定', 40, 'xp'), ('NP 指定', 40, 'np'), ('にゃんこチケット 指定', 45, 'normal_tickets'), ('レアチケット 指定', 45, 'rare_tickets'), ('プラチナチケット 指定', 45, 'platinum_tickets'), ('レジェンドチケット 指定', 45, 'legend_tickets'), ('リーダーシップ 指定', 45, 'leadership'), ('バトルアイテム全種 指定', 45, 'battle'), ('ネコビタン全種 指定', 45, 'catamins'), ('キャッツアイ全種 指定', 45, 'catseyes'), ('城素材全種 指定', 45, 'materials'), ('マタタビ全種 指定', 45, 'fruit'), ('獣石全種 指定', 40, 'stones'), ('本能玉全種 指定', 140, 'orbs'), ('福引チケット全種 指定', 50, 'lucky_tickets'), ('使い放題アイテム3種 時間指定 分', 30, 'endless_all'), ('プラチナのかけら 指定', 45, 'platinum_shards'), ('1億DL記念チケット 指定', 45, 'hundred_million_ticket'), ('ふしぎな宝箱全種 指定', 45, 'treasure_chests'), ('にゃんこクラブ会員番号 指定', 90, 'officer_id'), ('にゃんこクラブ累計入会回数 指定', 40, 'renewals'), ('プレイ時間指定 時間', 40, 'playtime')]
    items = []
    for category, rows in enumerate(groups):
        for name, price, operation, value in rows:
            items.append(dict(id=f'{operation}_fixed', category=category, name=name, price=price, operation=operation, value=value))
    for name, price, operation in custom:
        items.append(dict(id=f'{operation}_custom', category=3, name=name, price=price, operation=operation, value=None, minimum=0, maximum=limits[operation]))
    return items

def load_catalog(root):
    path = Path(root) / 'Items.json'
    items = json.loads(path.read_text(encoding='utf-8')) if path.exists() else defaults()
    if not isinstance(items, list):
        raise ValueError('Items.jsonは新形式のメニュー一覧に更新してください。')
    known = {row['id']: row for row in defaults()}
    if len({row['id'] for row in items}) != len(items):
        raise ValueError('メニューIDが重複しています。')
    for row in items:
        if row['id'] not in known or row['operation'] != known[row['id']]['operation']:
            raise ValueError('未対応のメニューです。')
        if not isinstance(row['price'], int) or not 0 <= row['price'] <= 1000000:
            raise ValueError('価格は0〜1000000の整数で指定してください。')
        if row['category'] != known[row['id']]['category']:
            raise ValueError('メニューのカテゴリが異なります。')
    return {row['id']: row for row in items}

def selections(catalog, selected, values, prices=None):
    rows, operations = ([], set())
    for item_id in sorted(selected, key=list(catalog).index):
        item = dict(catalog[item_id])
        operation = item['operation']
        if operation in operations:
            raise ValueError(f"{item['name']} は同じ内容の固定メニューと同時に選べません。")
        operations.add(operation)
        if item['value'] is None:
            value = values.get(item_id)
            if not isinstance(value, int) or not item['minimum'] <= value <= item['maximum']:
                raise ValueError(f"{item['name']} の指定値を入力してください。")
            item['value'] = value
        item['price'] = (prices or {}).get(item_id, item['price'])
        rows.append(item)
    if not rows:
        raise ValueError('メニューを選択してください。')
    if 'endless_all' in operations and operations.intersection({'endless_bon', 'endless_cpu', 'endless_sniper'}):
        raise ValueError('使い放題3種まとめてと、単品の使い放題は同時に選べません。')
    return rows
