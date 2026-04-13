# 三人日麻完整版
# 規則：三麻（萬子只有1m/9m）、碰/槓/立直/胡牌、LLM決策

import random
from collections import Counter

from game.Player import LLM_discard_tile, LLM_other_action, LLM_analyze_round

# ─────────────────────────────────────────
# 牌組建立
# ─────────────────────────────────────────

def create_tiles():
    tiles = []
    for s in ['m', 'p', 's']:
        for n in range(1, 10):
            if s == 'm' and n not in [1, 9]:
                continue
            tiles += [f"{n}{s}"] * 4
    for h in ['E', 'S', 'W', 'N', 'P', 'F', 'C']:
        tiles += [h] * 4
    random.shuffle(tiles)
    return tiles

# ─────────────────────────────────────────
# 面子 / 胡牌判定
# ─────────────────────────────────────────

def is_honor(t):
    return t in ['E', 'S', 'W', 'N', 'P', 'F', 'C']

def is_terminal(t):
    return not is_honor(t) and t[0] in ['1', '9']

def can_form_melds(tiles):
    """遞迴判斷剩餘牌能否全部組成面子"""
    if not tiles:
        return True
    tiles = sorted(tiles)
    t = tiles[0]
    c = Counter(tiles)

    # 嘗試刻子
    if c[t] >= 3:
        rest = tiles.copy()
        for _ in range(3):
            rest.remove(t)
        if can_form_melds(rest):
            return True

    # 嘗試順子
    if not is_honor(t) and len(t) == 2:
        n, s = int(t[0]), t[1]
        seq = [f"{n}{s}", f"{n+1}{s}", f"{n+2}{s}"]
        if all(x in tiles for x in seq):
            rest = tiles.copy()
            for x in seq:
                rest.remove(x)
            if can_form_melds(rest):
                return True

    return False

def is_win(hand):
    """4面子+1雀頭"""
    tiles = sorted(hand)
    c = Counter(tiles)
    for t in list(c.keys()):
        if c[t] >= 2:
            rest = tiles.copy()
            rest.remove(t)
            rest.remove(t)
            if can_form_melds(rest):
                return True
    # 七對子
    if len(tiles) == 14:
        pairs = [t for t, cnt in c.items() if cnt >= 2]
        if len(pairs) == 7 and sum(c[t] // 2 for t in pairs) == 7:
            return True
    return False

def tenpai_tiles(hand):
    """回傳所有能讓手牌胡牌的牌（聽牌列表）"""
    all_tiles = set()
    for s in ['m', 'p', 's']:
        for n in range(1, 10):
            if s == 'm' and n not in [1, 9]:
                continue
            all_tiles.add(f"{n}{s}")
    for h in ['E', 'S', 'W', 'N', 'P', 'F', 'C']:
        all_tiles.add(h)

    waits = []
    for t in all_tiles:
        if is_win(hand + [t]):
            waits.append(t)
    return waits

def is_tenpai(hand):
    return len(tenpai_tiles(hand)) > 0

# ─────────────────────────────────────────
# 役種判定
# ─────────────────────────────────────────

def calc_han(player, win_tile, tsumo=True):
    hand = player.hand + [win_tile]
    melds = player.melds
    han = 0
    yaku = []

    # 立直
    if player.riichi:
        han += 1
        yaku.append("立直")

    # 門前清自摸
    if tsumo and not melds:
        han += 1
        yaku.append("門前清自摸")

    # 斷么九（手牌+副露都沒有1/9/字牌）
    all_tiles = hand + [t for m in melds for t in m['tiles']]
    if all(not is_honor(t) and not is_terminal(t) for t in all_tiles):
        han += 1
        yaku.append("斷么九")

    # 平和（門前、全順子、雀頭非役牌）
    if not melds and not player.riichi:
        c = Counter(hand)
        # 簡化：沒有刻子
        if all(v < 3 for v in c.values()):
            han += 1
            yaku.append("平和")

    # 七對子
    c = Counter(hand)
    pairs = [t for t, cnt in c.items() if cnt >= 2]
    if len(pairs) == 7 and sum(c[t] // 2 for t in pairs) == 7:
        han += 2
        yaku.append("七對子")

    # 役牌（中發白）
    for tile, name in [('P', '白'), ('F', '發'), ('C', '中')]:
        if c[tile] >= 3:
            han += 1
            yaku.append(f"役牌:{name}")

    # 無役保底（有副露時需要役）
    if han == 0:
        return 0, []

    return han, yaku

def han_to_points(han, tsumo=True):
    """簡化點數表"""
    table = {1: 1000, 2: 2000, 3: 3900, 4: 7700, 5: 8000,
             6: 12000, 7: 12000, 8: 16000, 9: 16000, 10: 16000,
             11: 24000, 12: 24000}
    return table.get(min(han, 12), 32000)

# ─────────────────────────────────────────
# 玩家類別
# ─────────────────────────────────────────

class Player:
    def __init__(self, name):
        self.name = name
        self.hand = []
        self.melds = []
        self.riichi = False
        self.riichi_tile = None
        self.score = 25000

    def draw(self, tile):
        self.hand.append(tile)

    def discard(self, game_log, discard_pool):
        tile = LLM_discard_tile(self, game_log, discard_pool)
        if tile not in self.hand:
            tile = self.hand[-1]
        self.hand.remove(tile)
        return tile

    def can_pon(self, tile):
        return self.hand.count(tile) >= 2

    def can_kan(self, tile):
        return self.hand.count(tile) >= 3

    def do_pon(self, tile):
        for _ in range(2):
            self.hand.remove(tile)
        self.melds.append({'type': 'pon', 'tiles': [tile, tile, tile]})

    def do_kan(self, tile):
        for _ in range(3):
            self.hand.remove(tile)
        self.melds.append({'type': 'kan', 'tiles': [tile, tile, tile, tile]})

    def declare_riichi(self, discard_tile):
        self.riichi = True
        self.riichi_tile = discard_tile
        self.score -= 1000
        print(f"\n  [{self.name}] 立直！扣 1000 點，剩餘 {self.score}")

# ─────────────────────────────────────────
# 遊戲主體
# ─────────────────────────────────────────

class MahjongGame:
    def __init__(self):
        self.tiles = create_tiles()
        self.players = [Player(f"P{i}") for i in range(3)]
        self.turn = 0
        self.game_log = []
        self.riichi_pool = 0
        self.round_num = 0
        self.round_discards = {p.name: [] for p in self.players}
        self.discard_pool = {}   # tile -> 已打出張數（全局）

    def deal(self):
        for _ in range(13):
            for p in self.players:
                p.draw(self.tiles.pop())
        print("發牌完成")
        for p in self.players:
            print(f"\n  {p.name}: {sorted(p.hand)}")

    def _log(self, entry):
        self.game_log.append(entry)
        # print(f"\n  [LOG] {entry}")

    def _ask_other_players(self, discard_tile, discarder_idx):
        """詢問其他玩家是否碰/槓/胡，優先級：ron > kan > pon"""
        # 胡牌優先，問所有人
        for i, p in enumerate(self.players):
            if i == discarder_idx:
                continue
            if is_win(p.hand + [discard_tile]):
                action = self._ask_action(p, discard_tile, ['ron', 'skip'])
                if action == 'ron':
                    return ('ron', i)

        # 碰/槓：收集所有玩家的意願，取優先級最高者
        candidates = []  # (priority, action, player_idx)
        for i, p in enumerate(self.players):
            if i == discarder_idx:
                continue
            options = ['skip']
            if p.can_kan(discard_tile):
                options.insert(0, 'kan')
            if p.can_pon(discard_tile):
                options.insert(0, 'pon')
            if len(options) > 1:
                action = self._ask_action(p, discard_tile, options)
                if action == 'kan':
                    candidates.append((2, 'kan', i))
                elif action == 'pon':
                    candidates.append((1, 'pon', i))

        if candidates:
            candidates.sort(key=lambda x: -x[0])  # 優先級高的先
            _, action, i = candidates[0]
            p = self.players[i]
            if action == 'pon':
                p.do_pon(discard_tile)
                return ('pon', i)
            elif action == 'kan':
                p.do_kan(discard_tile)
                return ('kan', i)

        return (None, None)

    def _ask_action(self, player, tile, options):
        return LLM_other_action(player, tile, options, self.game_log, self.discard_pool)

    def _handle_discard(self, discarder_idx, discard_tile):
        """處理打牌後的搶牌流程，回傳下一個行動玩家 index"""
        action, actor_idx = self._ask_other_players(discard_tile, discarder_idx)

        if action == 'ron':
            p = self.players[actor_idx]
            han, yaku = calc_han(p, discard_tile, tsumo=False)
            if han > 0:
                points = han_to_points(han)
                print(f"\n★ {p.name} 榮和！役: {yaku}，{han}飜，{points}點")
                self.players[discarder_idx].score -= points
                p.score += points + self.riichi_pool
                self.riichi_pool = 0
                return 'ron', actor_idx
            else:
                print(f"\n  {p.name} 無役，不能胡")

        elif action == 'pon':
            p = self.players[actor_idx]
            print(f"\n  {p.name} 碰 {discard_tile}！副露: {p.melds}")
            discard = p.discard(self.game_log, self.discard_pool)
            self.discard_pool[discard] = self.discard_pool.get(discard, 0) + 1
            self.round_discards[p.name].append(discard)
            self._log({'player': p.name, 'action': 'pon', 'tile': discard_tile, 'discard': discard})
            return 'pon', actor_idx

        elif action == 'kan':
            p = self.players[actor_idx]
            print(f"\n  {p.name} 槓 {discard_tile}！")
            if self.tiles:
                p.draw(self.tiles.pop())
            discard = p.discard(self.game_log, self.discard_pool)
            self.discard_pool[discard] = self.discard_pool.get(discard, 0) + 1
            self.round_discards[p.name].append(discard)
            self._log({'player': p.name, 'action': 'kan', 'tile': discard_tile, 'discard': discard})
            return 'kan', actor_idx

        return None, None

    def play(self):
        self.deal()
        print(f"\n剩餘牌數: {len(self.tiles)}\n")

        while self.tiles:
            p = self.players[self.turn]
            tile = self.tiles.pop()
            p.draw(tile)

            print(f"\n{'='*40}")
            print(f"[{p.name}] 摸牌: {tile}  手牌: {sorted(p.hand)}")

            # 自摸胡牌
            if is_win(p.hand):
                han, yaku = calc_han(p, tile, tsumo=True)
                if han > 0:
                    points = han_to_points(han)
                    print(f"\n★ {p.name} 自摸！役: {yaku}，{han}飜，{points}點")
                    each = points // 2
                    for i, other in enumerate(self.players):
                        if i != self.turn:
                            other.score -= each
                    p.score += each * 2 + self.riichi_pool
                    self.riichi_pool = 0
                    self._show_scores()
                    return

            # 立直判定
            if not p.riichi and not p.melds and is_tenpai(p.hand):
                if random.random() < 0.6:
                    discard = p.discard(self.game_log, self.discard_pool)
                    p.declare_riichi(discard)
                    self.riichi_pool += 1000
                    self.discard_pool[discard] = self.discard_pool.get(discard, 0) + 1
                    self.round_discards[p.name].append(discard)
                    self._log({'player': p.name, 'action': 'riichi', 'discard': discard})
                    result, actor = self._handle_discard(self.turn, discard)
                    if result == 'ron':
                        self._show_scores()
                        return
                    self.turn = (self.turn + 1) % 3
                    continue

            # 立直中不能換牌
            if p.riichi:
                discard = p.hand[-1]
                p.hand.remove(discard)
            else:
                discard = p.discard(self.game_log, self.discard_pool)

            print(f"\n  [{p.name}] 打出: {discard}  剩餘手牌: {sorted(p.hand)}")
            self._log({'player': p.name, 'action': 'discard', 'tile': tile, 'discard': discard, 'hand': sorted(p.hand)})
            # 更新棄牌池
            self.discard_pool[discard] = self.discard_pool.get(discard, 0) + 1
            self.round_discards[p.name].append(discard)

            result, actor = self._handle_discard(self.turn, discard)
            if result == 'ron':
                self._show_scores()
                return
            elif result in ('pon', 'kan'):
                self.turn = actor
                continue

            self.turn = (self.turn + 1) % 3
            # 每打完一圈（回到 P0）觸發分析
            if self.turn == 0:
                self._end_of_round_analysis()

        print("\n流局")
        self._check_ryukyoku()
        self._show_scores()

    def _end_of_round_analysis(self):
        self.round_num += 1
        print(f"\n{'─'*40}")
        print(f"第 {self.round_num} 圈結束，各玩家進行分析...")
        for p in self.players:
            LLM_analyze_round(p, self.round_discards, self.discard_pool, self.players)
        self.round_discards = {p.name: [] for p in self.players}
        print(f"{'─'*40}\n")

    def _check_ryukyoku(self):
        """流局：聽牌者收點"""
        tenpai_players = [p for p in self.players if is_tenpai(p.hand)]
        noten_players = [p for p in self.players if not is_tenpai(p.hand)]
        if len(tenpai_players) == 0 or len(tenpai_players) == 3:
            print("全員聽牌或全員不聽，不收點")
            return
        total = 3000
        gain = total // len(tenpai_players)
        loss = total // len(noten_players)
        for p in tenpai_players:
            p.score += gain
            print(f"\n  {p.name} 聽牌，+{gain}")
        for p in noten_players:
            p.score -= loss
            print(f"\n  {p.name} 不聽，-{loss}")

    def _show_scores(self):
        print("\n─── 目前分數 ───")
        for p in self.players:
            print(f"\n  {p.name}: {p.score}")

