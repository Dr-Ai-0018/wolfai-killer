"""请求/响应 Pydantic schema 的模块根。

历史上这里还放过游戏域 dataclass（Role / Player 等），但跟实际游戏角色目录
（game_catalog.py）严重脱节，已删除。游戏域类型唯一来源是 game_catalog.py 与
game_engine.py 内的 Player dataclass。

本目录后续只放 Pydantic 请求/响应模型；按职责再细分子模块即可。
"""
