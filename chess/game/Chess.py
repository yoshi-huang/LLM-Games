"""
西洋棋遊戲主體，依賴 python-chess 套件。
安裝：pip install chess
"""

import chess
import chess.pgn
from game.ChessPlayer import LLM_select_piece, LLM_select_move, LLM_analyze

PIECE_NAMES = {
    chess.PAWN: '兵', chess.KNIGHT: '馬', chess.BISHOP: '象',
    chess.ROOK: '車', chess.QUEEN: '后', chess.KING: '王',
}

def board_visual(board: chess.Board) -> str:
    """回傳易讀的棋盤字串（黑方在上）"""
    lines = []
    lines.append("  a b c d e f g h")
    for rank in range(7, -1, -1):
        row = f"{rank+1} "
        for file in range(8):
            sq = chess.square(file, rank)
            piece = board.piece_at(sq)
            row += (piece.symbol() if piece else '.') + ' '
        lines.append(row)
    return '\n'.join(lines)

def movable_pieces_info(board: chess.Board) -> dict:
    """回傳 {square_name: legal_move_count} for 當前行動方"""
    info = {}
    for move in board.legal_moves:
        sq = chess.square_name(move.from_square)
        info[sq] = info.get(sq, 0) + 1
    return info

def legal_moves_for_square(board: chess.Board, square_name: str) -> list[str]:
    """回傳某格棋子的所有合法 UCI 移動"""
    sq = chess.parse_square(square_name)
    return [m.uci() for m in board.legal_moves if m.from_square == sq]

def legal_moves_with_danger(board: chess.Board, square_name: str) -> list[dict]:
    """
    回傳某格棋子的合法移動，每步附帶危險資訊：
    - move: UCI
    - captures: 吃掉的對方棋子名稱（若有）
    - danger: 移動後目標格是否被對方攻擊（會被吃）
    - danger_by: 攻擊者列表
    """
    sq = chess.parse_square(square_name)
    opp_color = not board.turn
    piece_names = {chess.PAWN:'兵', chess.KNIGHT:'馬', chess.BISHOP:'象',
                   chess.ROOK:'車', chess.QUEEN:'后', chess.KING:'王'}
    result = []
    for move in board.legal_moves:
        if move.from_square != sq:
            continue
        # 吃子資訊
        target = board.piece_at(move.to_square)
        captures = piece_names[target.piece_type] if target and target.color == opp_color else None
        # 模擬走棋後，檢查目標格是否被對方攻擊
        board.push(move)
        attackers = board.attackers(opp_color, move.to_square)
        danger_by = [piece_names[board.piece_at(a).piece_type] for a in attackers if board.piece_at(a)]
        board.pop()
        result.append({
            "move": move.uci(),
            "captures": captures,
            "danger": len(danger_by) > 0,
            "danger_by": danger_by,
        })
    return result

def format_moves_with_danger(moves: list[dict]) -> str:
    lines = []
    for m in moves:
        parts = [m["move"]]
        if m["captures"]:
            parts.append(f"吃{m['captures']}")
        if m["danger"]:
            parts.append(f"⚠️危險(會被{'/'.join(m['danger_by'])}吃)")
        else:
            parts.append("安全")
        lines.append("  " + "  ".join(parts))
    return '\n'.join(lines)

def threat_info(board: chess.Board) -> dict:
    """
    回傳威脅資訊：
    - can_capture: 我方本回合可以吃掉的對方棋子 [(from_sq, to_sq, piece_name)]
    - under_threat: 我方被對方威脅的棋子 [(sq, piece_name, attackers)]
    - can_protect: 我方可以保護的己方棋子（被威脅且有友方可守） [(sq, piece_name)]
    """
    my_color = board.turn
    opp_color = not my_color
    piece_names = {chess.PAWN:'兵', chess.KNIGHT:'馬', chess.BISHOP:'象',
                   chess.ROOK:'車', chess.QUEEN:'后', chess.KING:'王'}
    piece_values = {chess.PAWN:1, chess.KNIGHT:3, chess.BISHOP:3,
                    chess.ROOK:5, chess.QUEEN:9, chess.KING:99}

    # 可吃子：我方合法步中目標格有對方棋子
    can_capture = []
    seen_captures = set()
    for move in board.legal_moves:
        target = board.piece_at(move.to_square)
        if target and target.color == opp_color:
            key = (chess.square_name(move.from_square), chess.square_name(move.to_square))
            if key not in seen_captures:
                seen_captures.add(key)
                attacker = board.piece_at(move.from_square)
                can_capture.append({
                    "from": chess.square_name(move.from_square),
                    "to": chess.square_name(move.to_square),
                    "capture": piece_names[target.piece_type],
                    "capture_value": piece_values[target.piece_type],
                    "by": piece_names[attacker.piece_type] if attacker else '?',
                })

    # 被威脅：我方棋子被對方攻擊
    under_threat = []
    for sq in chess.SQUARES:
        piece = board.piece_at(sq)
        if piece and piece.color == my_color:
            attackers = board.attackers(opp_color, sq)
            if attackers:
                attacker_names = [piece_names[board.piece_at(a).piece_type] for a in attackers if board.piece_at(a)]
                defenders = board.attackers(my_color, sq)
                under_threat.append({
                    "sq": chess.square_name(sq),
                    "piece": piece_names[piece.piece_type],
                    "value": piece_values[piece.piece_type],
                    "attacked_by": attacker_names,
                    "defenders": len(defenders),
                })

    # 可保護：被威脅且防守者不足的己方棋子，我方有棋子可移動過去保護
    can_protect = []
    threatened_sqs = {t["sq"] for t in under_threat if t["defenders"] == 0}
    for tsq_name in threatened_sqs:
        tsq = chess.parse_square(tsq_name)
        piece = board.piece_at(tsq)
        if not piece:
            continue
        # 找我方可以移動到能攻擊 tsq 的格子（即走完後能守護）
        protectors = []
        for move in board.legal_moves:
            mover = board.piece_at(move.from_square)
            if not mover or mover.color != my_color:
                continue
            # 模擬走棋後，檢查 tsq 的防守者
            board.push(move)
            new_defenders = board.attackers(my_color, tsq)
            board.pop()
            if new_defenders:
                protectors.append(chess.square_name(move.from_square))
        if protectors:
            can_protect.append({
                "sq": tsq_name,
                "piece": piece_names[piece.piece_type],
                "can_protect_by": protectors[:3],  # 最多列3個
            })

    return {
        "can_capture": sorted(can_capture, key=lambda x: -x["capture_value"]),
        "under_threat": sorted(under_threat, key=lambda x: -x["value"]),
        "can_protect": can_protect,
    }

def format_threat_info(ti: dict) -> str:
    """將 threat_info 格式化成 prompt 用的字串"""
    lines = []

    if ti["can_capture"]:
        lines.append("【可吃子】")
        for c in ti["can_capture"]:
            lines.append(f"  {c['by']}({c['from']}) 可吃 {c['capture']}({c['to']})，價值{c['capture_value']}")
    else:
        lines.append("【可吃子】無")

    if ti["under_threat"]:
        lines.append("【被威脅】")
        for t in ti["under_threat"]:
            def_str = f"，有{t['defenders']}個防守" if t["defenders"] else "，無防守！"
            lines.append(f"  {t['piece']}({t['sq']}) 被 {'/'.join(t['attacked_by'])} 攻擊{def_str}")
    else:
        lines.append("【被威脅】無")

    if ti["can_protect"]:
        lines.append("【可保護】")
        for p in ti["can_protect"]:
            lines.append(f"  {p['piece']}({p['sq']}) 無防守，可由 {p['can_protect_by']} 保護")
    else:
        lines.append("【可保護】無需額外保護")

    return '\n'.join(lines)


class ChessGame:
    def __init__(self, white_name="White", black_name="Black"):
        self.board = chess.Board()
        self.players = {
            chess.WHITE: white_name,
            chess.BLACK: black_name,
        }
        self.memories = {
            chess.WHITE: "",
            chess.BLACK: "",
        }
        self.move_history = []  # list of UCI strings

    def _color_str(self, color: bool) -> str:
        return "白" if color == chess.WHITE else "黑"

    def _last_opponent_move(self, color: bool) -> str:
        """對手上一步"""
        # 找最後一步是對手走的
        for uci in reversed(self.move_history[:-1] if self.move_history else []):
            return uci
        return "（無）"

    def play(self):
        print("=== 西洋棋 LLM 對戰 ===")
        print(board_visual(self.board))

        while not self.board.is_game_over():
            color = self.board.turn
            name = self.players[color]
            color_str = self._color_str(color)
            print(f"\n{'='*40}")
            print(f"[{name}] 執{color_str}方，第 {self.board.fullmove_number} 手")
            print(board_visual(self.board))

            # 對手上一步
            opp_last = self.move_history[-1] if self.move_history else "（無）"

            # ── 步驟 1：讀取記憶（已存在 self.memories[color]）──
            memory = self.memories[color]

            # ── 步驟 2 & 3：選棋子 → 選移動步（可返回步驟2）──
            move_uci, piece_reasoning, move_reasoning = self._select_piece_and_move(color, name, color_str, memory)

            # 執行移動
            move = chess.Move.from_uci(move_uci)
            san = self.board.san(move)
            self.board.push(move)
            self.move_history.append(move_uci)
            print(f"\n  [{name}] 走棋：{san} ({move_uci})")
            print(board_visual(self.board))

            # ── 步驟 4：書寫記憶 ──
            self.memories[color] = LLM_analyze(
                player_name=name,
                color=color,
                color_str=color_str,
                board=self.board,
                last_move=move_uci,
                opponent_last_move=opp_last,
                memory=memory,
                piece_reasoning=piece_reasoning,
                move_reasoning=move_reasoning,
            )

        # 遊戲結束
        result = self.board.result()
        print(f"\n{'='*40}")
        print(f"遊戲結束！結果：{result}")
        if self.board.is_checkmate():
            loser_color = self.board.turn
            winner = self.players[not loser_color]
            print(f"將死！{winner} 獲勝")
        elif self.board.is_stalemate():
            print("逼和（stalemate）")
        else:
            print("平局")

    def _select_piece_and_move(self, color, name, color_str, memory) -> tuple:
        """執行選棋子 → 選步驟的迴圈，回傳 (UCI, piece_reasoning, move_reasoning)"""
        max_outer = 5
        ti = threat_info(self.board)
        threat_str = format_threat_info(ti)

        for attempt in range(max_outer):
            # ── 步驟 2：選棋子 ──
            pieces_info = movable_pieces_info(self.board)
            piece_sq, piece_reasoning = LLM_select_piece(
                player_name=name,
                color=color,
                color_str=color_str,
                board=self.board,
                pieces_info=pieces_info,
                memory=memory,
                threat_str=threat_str,
            )

            if piece_sq not in pieces_info:
                print(f"  [{name}] 選了無效棋子 {piece_sq}，重選... ({attempt+1}/{max_outer})")
                continue

            # ── 步驟 3：選移動步（本輪的 piece_reasoning 傳入）──
            legal_detail = legal_moves_with_danger(self.board, piece_sq)
            legal = [m["move"] for m in legal_detail]

            if not legal:
                print(f"  [{name}] {piece_sq} 無合法步（不應發生），重選...")
                continue

            piece = self.board.piece_at(chess.parse_square(piece_sq))
            piece_name = PIECE_NAMES.get(piece.piece_type, '?') if piece else '?'

            move_uci, move_reasoning = LLM_select_move(
                player_name=name,
                color=color,
                color_str=color_str,
                board=self.board,
                piece_sq=piece_sq,
                piece_name=piece_name,
                legal_moves=legal,
                legal_moves_str=format_moves_with_danger(legal_detail),
                memory=memory,
                threat_str=threat_str,
                piece_reasoning=piece_reasoning,  # 本輪選棋子的 reasoning
            )

            if move_uci == 'reselect':
                print(f"  [{name}] 要求重選棋子... ({attempt+1}/{max_outer})")
                continue  # 回到步驟2，piece_reasoning 會在下輪被新值覆蓋

            if move_uci in legal:
                return move_uci, piece_reasoning, move_reasoning

            print(f"  [{name}] 移動 {move_uci} 不合法，重選棋子... ({attempt+1}/{max_outer})")

        # fallback：隨機走一步
        import random
        fallback = random.choice(list(self.board.legal_moves)).uci()
        print(f"  [{name}] 超過重試上限，隨機走 {fallback}")
        return fallback, '', ''
