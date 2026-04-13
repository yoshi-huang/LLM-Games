import json
import re
import os
from datetime import datetime

from LLM_client import LocalLLM

def format_remaining_tiles(discard_pool):
    """回傳場上已打出的牌還剩幾張的字串，只列出有被打出過的牌"""
    all_tiles = []
    for s in ['m', 'p', 's']:
        for n in range(1, 10):
            if s == 'm' and n not in [1, 9]:
                continue
            all_tiles.append(f"{n}{s}")
    all_tiles += ['E', 'S', 'W', 'N', 'P', 'F', 'C']

    lines = []
    for tile in all_tiles:
        used = discard_pool.get(tile, 0)
        if used > 0:
            lines.append(f"{tile}: 剩{4 - used}張（已出{used}張）")
    return "\n".join(lines) if lines else "尚無棄牌"

llm = LocalLLM()

PLAYER_MODELS = {
    "P0": "llama3.2:3b",
    "P1": "llama3.2:3b",
    "P2": "llama3.2:3b",
}

# log 檔路徑，每局一個檔
_LOG_PATH = f"logs/game_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"

def _ensure_log_dir():
    os.makedirs("logs", exist_ok=True)

def _write_log(entry: dict):
    _ensure_log_dir()
    with open(_LOG_PATH, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')

def _load_prompt(path):
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()

def _parse_json_response(text):
    # 剝掉 markdown code block（```json ... ``` 或 ``` ... ```）
    text = re.sub(r'```(?:json)?\s*', '', text).strip()
    # 直接解析
    try:
        return json.loads(text)
    except Exception:
        pass
    # 找最外層 JSON 物件（貪婪匹配，處理巢狀結構）
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except Exception:
            pass
    return None

def _get_model(player):
    return PLAYER_MODELS.get(player.name, "llama3.2:3b")

def LLM_discard_tile(player, game_log, discard_pool, max_retries=3):
    rule = _load_prompt('prompt/rule.txt')
    template = _load_prompt('prompt/My_round.txt')
    model = _get_model(player)

    goal = getattr(player, 'short_term_goal', '盡快湊成4面子+1雀頭，優先打孤張和字牌')
    remaining = format_remaining_tiles(discard_pool)

    base_prompt = template.format(
        rule=rule,
        short_term_goals=goal,
        self_name=player.name,
        hand=sorted(player.hand),
        remaining_tiles=remaining,
    )

    tile = None
    reasoning = ""
    parse_ok = False
    response = ""
    data = None

    for attempt in range(max_retries):
        if attempt == 0:
            prompt = base_prompt
        else:
            prompt = (
                base_prompt +
                f"\n\n[重試第{attempt}次] 你上次回答的牌「{last_candidate}」不在你的手牌中。"
                f"你的手牌是 {sorted(player.hand)}，請只從手牌中選一張打出。"
            )

        response = llm.chat([{"role": "user", "content": prompt}], model=model)
        data = _parse_json_response(response)

        discard_key = next((k for k in (data or {}) if k.lower() in ('discard', 'descard', 'tile')), None)
        if data and discard_key:
            last_candidate = data[discard_key].strip()
            if last_candidate in player.hand:
                tile = last_candidate
                reasoning = data.get('reasoning', '')
                parse_ok = True
                break
        else:
            last_candidate = '（無法解析）'

        print(f"\n  [{player.name}] 第{attempt+1}次回答無效（{last_candidate}不在手牌），重試...")

    if tile is None:
        tile = player.hand[-1]

    _write_log({
        "event": "discard",
        "player": player.name,
        "model": model,
        "hand": sorted(player.hand),
        "raw_response": response,
        "parsed": data,
        "tile": tile,
        "reasoning": reasoning,
        "parse_ok": parse_ok,
    })

    status = f"理由: {reasoning}" if parse_ok else "解析失敗，打最後一張"
    print(f"\n  [{player.name}({model})] 打出: {tile}  {status}")
    return tile


def LLM_other_action(player, discard_tile, options, game_log, discard_pool):
    rule = _load_prompt('prompt/rule.txt')
    template = _load_prompt('prompt/Other_people_round.txt')
    model = _get_model(player)

    remaining = format_remaining_tiles(discard_pool)
    options_str = "\n".join([f"- {o}" for o in options])
    prompt = template.format(
        rule=rule,
        short_term_goals=getattr(player, 'short_term_goal', '盡快胡牌，有役才胡'),
        self_name=player.name,
        hand=sorted(player.hand),
        self_mover="對手",
        discard=discard_tile,
        remaining_tiles=remaining,
    )
    prompt += f"\n可選動作：\n{options_str}\n\n請輸出 JSON，格式：{{\"action\": \"選項\", \"reasoning\": \"理由\"}}"

    response = llm.chat([{"role": "user", "content": prompt}], model=model)
    data = _parse_json_response(response)

    action = None
    reasoning = ""
    parse_ok = False

    if data and 'action' in data:
        candidate = data['action'].strip()
        if candidate in options:
            action = candidate
            reasoning = data.get('reasoning', '')
            parse_ok = True

    if action is None:
        action = 'skip'

    _write_log({
        "event": "other_action",
        "player": player.name,
        "model": model,
        "hand": sorted(player.hand),
        "discard_tile": discard_tile,
        "options": options,
        "raw_response": response,
        "parsed": data,
        "action": action,
        "reasoning": reasoning,
        "parse_ok": parse_ok,
    })

    if action == 'skip':
        print(f"\n  [{player.name}({model})] skip")
    else:
        status = f"理由: {reasoning}" if parse_ok else "解析失敗，選擇 skip"
        print(f"\n  [{player.name}({model})] 選擇: {action}  {status}")
    return action


def LLM_analyze_round(player, round_discards, discard_pool, all_players):
    rule = _load_prompt('prompt/rule.txt')
    template = _load_prompt('prompt/Analysis.txt')
    model = _get_model(player)

    remaining = format_remaining_tiles(discard_pool)
    discards_str = "\n".join(
        f"  {name}: {tiles}"
        for name, tiles in round_discards.items()
        if name != player.name
    )
    melds_str = str(player.melds) if player.melds else "無"

    prompt = template.format(
        rule=rule,
        self_name=player.name,
        hand=sorted(player.hand),
        melds=melds_str,
        round_discards=discards_str,
        remaining_tiles=remaining,
    )

    response = llm.chat([{"role": "user", "content": prompt}], model=model)
    data = _parse_json_response(response)

    goal = None
    analysis = {}

    if data:
        raw_goal = data.get('short_term_goal')
        goal = raw_goal.strip() if isinstance(raw_goal, str) and raw_goal.strip() else None
        analysis = data.get('opponent_analysis', {}) or {}

    if goal:
        player.short_term_goal = goal
    else:
        # fallback：保留上一輪目標或預設
        if not hasattr(player, 'short_term_goal'):
            player.short_term_goal = '盡快湊成4面子+1雀頭，優先打孤張和字牌'

    _write_log({
        "event": "round_analysis",
        "player": player.name,
        "model": model,
        "hand": sorted(player.hand),
        "round_discards": round_discards,
        "raw_response": response,
        "parsed": data,
        "opponent_analysis": analysis,
        "short_term_goal": player.short_term_goal,
    })

    print(f"\n  [{player.name}({model})] 分析完成")
    for name, ana in analysis.items():
        print(f"\n    對手 {name}: {ana}")
    print(f"\n    短期目標: {player.short_term_goal}")
