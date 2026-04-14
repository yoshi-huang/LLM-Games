from game.Chess import ChessGame
from game.ChessPlayer import PLAYER_MODELS

if __name__ == '__main__':
    print("=== 西洋棋 LLM 對戰 ===")
    print("模型設定：")
    for name, model in PLAYER_MODELS.items():
        print(f"  {name}: {model}")

    game = ChessGame(white_name="White", black_name="Black")
    game.play()
