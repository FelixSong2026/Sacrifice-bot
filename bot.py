"""Lichess Bot API client with engine-approved sacrifice selection."""

from __future__ import annotations

import json
import logging
import os
import random
import threading
from pathlib import Path
from typing import Any

import chess
import chess.engine
import requests

from sacrifice import choose_sacrifice


LICHESS_URL = "https://lichess.org"
EVENT_STREAM_PATH = "/api/stream/event"
LOG = logging.getLogger("sacrifice-bot")


def load_token() -> str:
    token = os.getenv("LICHESS_TOKEN")
    if token:
        return token

    env_file = Path(".env")
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                if key.strip() == "LICHESS_TOKEN" and value.strip():
                    return value.strip().strip("'\"")

    raise RuntimeError("Set LICHESS_TOKEN or add it to .env")


def load_environment() -> None:
    """Load project configuration from .env without requiring dotenv."""
    env_file = Path(".env")
    if not env_file.exists():
        return

    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            key = key.strip()
            if key and key not in os.environ:
                os.environ[key] = value.strip().strip("'\"")


def sacrifice_budget(minimum: int, maximum: int) -> int:
    """Choose a random sacrifice count within the configured range."""
    if minimum < 0 or maximum < minimum:
        raise ValueError("Sacrifice budget range is invalid")
    return random.randint(minimum, maximum)


def is_acceptable_casual_challenge(challenge: dict[str, Any]) -> bool:
    """Return whether a challenge is casual and supported by the bot."""
    return (
        challenge.get("rated") is False
        and challenge.get("variant", {}).get("key") == "standard"
    )


class LichessApi:
    def __init__(self, token: str) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "User-Agent": "Sacrifice-bot/1.0",
            }
        )

    def get_json(self, path: str) -> dict[str, Any]:
        response = self.session.get(f"{LICHESS_URL}{path}", timeout=15)
        response.raise_for_status()
        return response.json()

    def post(self, path: str) -> requests.Response:
        response = self.session.post(f"{LICHESS_URL}{path}", timeout=15)
        response.raise_for_status()
        return response

    def stream(self, path: str):
        with self.session.get(
            f"{LICHESS_URL}{path}",
            stream=True,
            timeout=(10, 60),
        ) as response:
            response.raise_for_status()
            for raw_line in response.iter_lines(decode_unicode=True):
                if raw_line:
                    yield raw_line


def board_from_state(
    initial_fen: str | None,
    moves: str,
) -> chess.Board:
    fen = initial_fen
    if not fen or fen == "startpos":
        fen = chess.STARTING_FEN
    board = chess.Board(fen)
    for move_uci in moves.split():
        board.push_uci(move_uci)
    return board


def game_color(game: dict[str, Any], account_id: str) -> chess.Color:
    account_id = account_id.lower()
    for color, player_key in (
        (chess.WHITE, "white"),
        (chess.BLACK, "black"),
    ):
        player = game[player_key]
        identities = (
            player.get("id"),
            player.get("name"),
        )
        if any(
            isinstance(identity, str)
            and identity.lower() == account_id
            for identity in identities
        ):
            return color
    raise RuntimeError("The account is not a player in this game")


def move_time_seconds(
    board: chess.Board,
    state: dict[str, Any],
    configured_seconds: float,
) -> float:
    clock_key = "wtime" if board.turn == chess.WHITE else "btime"
    remaining_ms = state.get(clock_key)
    if not isinstance(remaining_ms, int):
        return configured_seconds
    return max(0.05, min(configured_seconds, remaining_ms / 30_000))


def play_game(
    api: LichessApi,
    game_id: str,
    account_id: str,
    engine: chess.engine.SimpleEngine,
    configured_seconds: float,
    max_eval_loss_cp: int,
    max_multipv: int,
    engine_lock: threading.Lock,
    sacrifice_minimum: int,
    sacrifice_maximum: int,
) -> None:
    initial_fen: str | None = None
    board: chess.Board | None = None
    bot_side: chess.Color | None = None
    game_finished = False
    sacrifice_target = sacrifice_budget(sacrifice_minimum, sacrifice_maximum)
    sacrifice_count = 0

    for line in api.stream(f"/api/bot/game/stream/{game_id}"):
        event = json.loads(line)
        event_type = event.get("type")

        if event_type == "gameFull":
            variant = event.get("variant", {}).get("key", "standard")
            if variant != "standard":
                LOG.warning("Skipping unsupported variant %s", variant)
                return
            initial_fen = event.get("initialFen")
            bot_side = game_color(event, account_id)
            state = event["state"]
            board = board_from_state(initial_fen, state.get("moves", ""))
        elif event_type == "gameState":
            state = event
            if board is None:
                board = board_from_state(initial_fen, state.get("moves", ""))
            else:
                board = board_from_state(initial_fen, state.get("moves", ""))
        else:
            continue

        if state.get("status") not in (None, "started", "created"):
            game_finished = True

        if game_finished or board is None or bot_side is None:
            break
        if board.is_game_over() or board.turn != bot_side:
            continue

        time_limit = move_time_seconds(board, state, configured_seconds)
        with engine_lock:
            choice = choose_sacrifice(
                board,
                engine,
                time_limit=time_limit,
                max_eval_loss_cp=max_eval_loss_cp,
                max_multipv=max_multipv,
                allow_sacrifice=sacrifice_count < sacrifice_target,
            )
        api.post(f"/api/bot/game/{game_id}/move/{choice.move.uci()}")
        if choice.sacrifice_cp > 0:
            sacrifice_count += 1
        LOG.info(
            "Game %s: %s (sacrifice=%s cp, eval=%s cp, "
            "sacrifices=%s/%s)",
            game_id,
            choice.move.uci(),
            choice.sacrifice_cp,
            choice.evaluation_cp,
            sacrifice_count,
            sacrifice_target,
        )


def run() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    load_environment()
    token = load_token()
    api = LichessApi(token)
    account = api.get_json("/api/account")
    account_id = account["id"]

    stockfish_path = os.getenv("STOCKFISH_PATH", "engine/stockfish")
    if not Path(stockfish_path).is_file():
        raise RuntimeError(
            f"Stockfish not found at {stockfish_path}; run "
            "python scripts/install_stockfish.py"
        )

    engine = chess.engine.SimpleEngine.popen_uci(stockfish_path)
    engine.configure(
        {
            "Threads": max(1, int(os.getenv("STOCKFISH_THREADS", "1"))),
            "Hash": max(16, int(os.getenv("STOCKFISH_HASH_MB", "128"))),
        }
    )

    configured_seconds = float(os.getenv("MOVE_TIME_SECONDS", "1.0"))
    max_eval_loss_cp = int(os.getenv("MAX_EVAL_LOSS_CP", "300"))
    max_multipv = int(os.getenv("MAX_MULTIPV", "20"))
    sacrifice_minimum = int(os.getenv("SACRIFICE_MIN_PER_GAME", "4"))
    sacrifice_maximum = int(os.getenv("SACRIFICE_MAX_PER_GAME", "6"))
    engine_lock = threading.Lock()

    try:
        for line in api.stream(EVENT_STREAM_PATH):
            event = json.loads(line)
            event_type = event.get("type")

            if event_type == "challenge":
                challenge = event["challenge"]
                if not is_acceptable_casual_challenge(challenge):
                    LOG.info(
                        "Ignoring challenge %s (rated=%s, variant=%s)",
                        challenge["id"],
                        challenge.get("rated"),
                        challenge.get("variant", {}).get("key"),
                    )
                    continue
                api.post(f"/api/challenge/{challenge['id']}/accept")
                LOG.info("Accepted challenge %s", challenge["id"])
            elif event_type == "gameStart":
                game_id = event["game"]["id"]
                thread = threading.Thread(
                    target=play_game,
                    args=(
                        api,
                        game_id,
                        account_id,
                        engine,
                        configured_seconds,
                        max_eval_loss_cp,
                        max_multipv,
                        engine_lock,
                        sacrifice_minimum,
                        sacrifice_maximum,
                    ),
                    daemon=True,
                )
                thread.start()
    finally:
        engine.quit()


if __name__ == "__main__":
    run()
