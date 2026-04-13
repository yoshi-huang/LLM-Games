from game.Riichi_Mahjong import MahjongGame

if __name__ == '__main__':
    import game.Player as player_module

    print("=== 三人日麻 ===")
    print("請為每位玩家設定 Ollama 模型名稱（直接 Enter 使用預設）")

    defaults = {"P0": "llama3.2:3b", "P1": "llama3.2:3b", "P2": "llama3.2:3b"}

    print("\n模型設定：")
    for name, model in player_module.PLAYER_MODELS.items():
        print(f"  {name}: {model}")

    game = MahjongGame()
    game.play()
