"""
西洋棋 LLM 決策層
流程：(1)讀記憶  (2)選棋子  (3)選移動步(可返回2)  (4)書寫記憶
"""

import json
import re
import os
from datetime import datetime

import chess

from LLM_client import LocalLLM

llm = LocalLLM()

PLAYER_MODELS = {
    "White": "gemma4:e2b",
    "Black": "gemma4:e2b",
}

_LOG_PATH = f"logs/chess_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"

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
    text = re.sub(r'```(?:json)?\s*', '', text).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except Exception:
            pass
    return None

def _format_memory(memory: str) -> str:
    """把記憶 JSON 展開成易讀的結構化文字"""
    if not memory:
        return '（無）'
    try:
        m = json.loads(memory)
    except Exception:
        return memory  # 非 JSON 直接回傳

    lines = []
    if m.get('short_term_goal'):
        lines.append(f"短期目標：{m['short_term_goal']}")
    if m.get('decision_review'):
        lines.append(f"上回決策回顧：{m['decision_review']}")
    if m.get('opponent_analysis'):
        lines.append(f"對手意圖：{m['opponent_analysis']}")
    preds = m.get('opponent_prediction', [])
    if preds:
        lines.append("對手預判：")
        for p in preds:
            lines.append(f"  步{p.get('step','?')}：{p.get('piece','?')} → {p.get('move','?')}，目的：{p.get('purpose','')}，應對：{p.get('counter','')}")
    if m.get('last_move'):
        lines.append(f"上回走棋：{m['last_move']}")
    return '\n'.join(lines) if lines else '（無）'

def _get_model(player_name):
    return PLAYER_MODELS.get(player_name, "llama3.2:3b")

def _board_visual(board: chess.Board) -> str:
    lines = ["  a b c d e f g h"]
    for rank in range(7, -1, -1):
        row = f"{rank+1} "
        for file in range(8):
            sq = chess.square(file, rank)
            piece = board.piece_at(sq)
            row += (piece.symbol() if piece else '.') + ' '
        lines.append(row)
    return '\n'.join(lines)


# ─────────────────────────────────────────
# 步驟 2：選棋子
# ─────────────────────────────────────────

def LLM_select_piece(player_name, color, color_str, board, pieces_info, memory, threat_str='', max_retries=3):
    rule = _load_prompt('prompt/chess_rule.txt')
    template = _load_prompt('prompt/chess_select_piece.txt')
    model = _get_model(player_name)

    goal = getattr(LLM_select_piece, f'_goal_{player_name}', '控制中心，盡快出動輕子')
    pieces_str = '\n'.join(f"  {sq}: {cnt}個合法步" for sq, cnt in sorted(pieces_info.items()))

    prompt = template.format(
        rule=rule,
        self_name=player_name,
        color=color_str,
        board_visual=_board_visual(board),
        short_term_goals=goal,
        memory=_format_memory(memory),
        movable_pieces=pieces_str,
        threat_info=threat_str or '（無威脅資訊）'
    )

    piece_sq = None
    response = ""
    data = None
    parse_ok = False

    for attempt in range(max_retries):
        response = llm.chat([{"role": "user", "content": prompt}], model=model)
        data = _parse_json_response(response)

        if data and 'piece_square' in data:
            candidate = data['piece_square'].strip().lower()
            if candidate in pieces_info:
                piece_sq = candidate
                parse_ok = True
                break
            else:
                prompt += f"\n\n[重試] {candidate} 不是可移動的棋子格。可選：{list(pieces_info.keys())}"
        else:
            prompt += f"\n\n[重試] 請輸出合法 JSON，包含 piece_square 欄位。"

    if piece_sq is None:
        piece_sq = sorted(pieces_info.keys())[0]

    _write_log({
        "event": "select_piece",
        "player": player_name,
        "model": model,
        "fen": board.fen(),
        "raw_response": response,
        "parsed": data,
        "piece_sq": piece_sq,
        "parse_ok": parse_ok,
    })

    reasoning = (data or {}).get('reasoning', '')
    print(f"\n  [{player_name}] 選棋子：{piece_sq}  {reasoning}")
    return piece_sq, reasoning


# ─────────────────────────────────────────
# 步驟 3：選移動步（可返回 reselect）
# ─────────────────────────────────────────

def LLM_select_move(player_name, color, color_str, board, piece_sq, piece_name, legal_moves,
                    legal_moves_str='', memory='', threat_str='', piece_reasoning='', max_retries=3):
    rule = _load_prompt('prompt/chess_rule.txt')
    template = _load_prompt('prompt/chess_select_move.txt')
    model = _get_model(player_name)

    goal = getattr(LLM_select_piece, f'_goal_{player_name}', '控制中心，盡快出動輕子')
    # 若有帶危險標記的字串就用，否則 fallback 純列表
    moves_display = legal_moves_str if legal_moves_str else '\n'.join(f"  {m}" for m in legal_moves)

    prompt = template.format(
        rule=rule,
        self_name=player_name,
        color=color_str,
        board_visual=_board_visual(board),
        short_term_goals=goal,
        memory=_format_memory(memory),
        piece_square=piece_sq,
        piece_name=piece_name,
        piece_reasoning=piece_reasoning or '（無）',
        legal_moves=moves_display,
        threat_info=threat_str or '（無威脅資訊）',
    )

    move_uci = None
    response = ""
    data = None
    parse_ok = False
    valid_choices = legal_moves + ['reselect']

    for attempt in range(max_retries):
        response = llm.chat([{"role": "user", "content": prompt}], model=model)
        data = _parse_json_response(response)

        if data and 'move' in data:
            candidate = data['move'].strip().lower()
            if candidate in valid_choices:
                move_uci = candidate
                parse_ok = True
                break
            else:
                prompt += f"\n\n[重試] {candidate} 不在合法步列表中。可選：{valid_choices}"
        else:
            prompt += f"\n\n[重試] 請輸出合法 JSON，包含 move 欄位。"

    if move_uci is None:
        # parse 完全失敗，回傳 reselect 讓外層重選棋子
        print(f"\n  [{player_name}] 無法解析移動步，要求重選棋子")
        move_uci = 'reselect'

    _write_log({
        "event": "select_move",
        "player": player_name,
        "model": model,
        "fen": board.fen(),
        "piece_sq": piece_sq,
        "raw_response": response,
        "parsed": data,
        "move": move_uci,
        "parse_ok": parse_ok,
    })

    reasoning = (data or {}).get('reasoning', '')
    print(f"\n  [{player_name}] 選移動步：{move_uci}  {reasoning}")
    return move_uci, reasoning


# ─────────────────────────────────────────
# 步驟 4：書寫記憶（分析並更新短期目標）
# ─────────────────────────────────────────

def LLM_analyze(player_name, color, color_str, board, last_move, opponent_last_move, memory,
                piece_reasoning='', move_reasoning='', max_retries=2):
    rule = _load_prompt('prompt/chess_rule.txt')
    template = _load_prompt('prompt/chess_analysis.txt')
    model = _get_model(player_name)

    # 對手棋子分佈（已移除，board_visual 已包含）
    opp_pieces_str = ''  # 保留變數避免舊程式碼報錯

    prompt = template.format(
        rule=rule,
        self_name=player_name,
        color=color_str,
        fen=board.fen(),
        last_move=last_move,
        opponent_last_move=opponent_last_move,
        piece_reasoning=piece_reasoning or '（無）',
        move_reasoning=move_reasoning or '（無）',
    )

    new_memory = memory  # fallback
    response = ""
    data = None

    for _ in range(max_retries):
        response = llm.chat([{"role": "user", "content": prompt}], model=model)
        data = _parse_json_response(response)
        if data and 'short_term_goal' in data:
            raw_goal = data['short_term_goal']
            goal = raw_goal.strip() if isinstance(raw_goal, str) else str(raw_goal)
            analysis = data.get('opponent_analysis', '')
            prediction = data.get('opponent_prediction', [])
            review = data.get('decision_review', '')
            setattr(LLM_select_piece, f'_goal_{player_name}', goal)
            new_memory = json.dumps({
                "short_term_goal": goal,
                "opponent_analysis": analysis,
                "opponent_prediction": prediction,
                "decision_review": review,
                "last_move": last_move,
            }, ensure_ascii=False)
            print(f"\n  [{player_name}] 記憶更新 → 目標：{goal}")
            print(f"             對手分析：{analysis}")
            if prediction:
                for p in prediction:
                    print(f"             預判步{p.get('step','?')}：{p.get('move','?')} ({p.get('purpose','')}) → 應對：{p.get('counter','')}")
            if review:
                print(f"             決策回顧：{review}")
            break

    _write_log({
        "event": "analyze",
        "player": player_name,
        "model": model,
        "fen": board.fen(),
        "last_move": last_move,
        "raw_response": response,
        "parsed": data,
        "new_memory": new_memory,
    })

    return new_memory
