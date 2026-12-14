import unittest
from unittest.mock import patch

import chess
import chess.engine

from bot import (
    EVENT_STREAM_PATH,
    game_color,
    is_acceptable_casual_challenge,
    sacrifice_budget,
)
from sacrifice import (
    choose_sacrifice,
    is_kingside_attack,
    material_for_side,
    sacrifice_in_pv,
)


class FakeEngine:
    def analyse(self, board, limit, multipv):
        return [
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(100),
                    board.turn,
                ),
                "pv": [
                    chess.Move.from_uci("e2e7"),
                    chess.Move.from_uci("e8e7"),
                ],
            },
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(50),
                    board.turn,
                ),
                "pv": [chess.Move.from_uci("e2e3")],
            },
        ]


class OpeningFakeEngine:
    def analyse(self, board, limit, multipv):
        return [
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(100),
                    board.turn,
                ),
                "pv": [chess.Move.from_uci("e2e4")],
            },
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(50),
                    board.turn,
                ),
                "pv": [
                    chess.Move.from_uci("h2h4"),
                    chess.Move.from_uci("e7e5"),
                    chess.Move.from_uci("c2c4"),
                    chess.Move.from_uci("g8f6"),
                    chess.Move.from_uci("b1c3"),
                    chess.Move.from_uci("f8b4"),
                    chess.Move.from_uci("c3d5"),
                    chess.Move.from_uci("f6d5"),
                ],
            },
        ]


class KnightSacrificeEngine:
    def analyse(self, board, limit, multipv):
        return [
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(100),
                    board.turn,
                ),
                "pv": [
                    chess.Move.from_uci("f5e7"),
                    chess.Move.from_uci("e8e7"),
                ],
            },
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(50),
                    board.turn,
                ),
                "pv": [chess.Move.from_uci("e1f1")],
            },
        ]


class PawnBlunderEngine:
    def analyse(self, board, limit, multipv):
        return [
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(100),
                    board.turn,
                ),
                "pv": [chess.Move.from_uci("e1f1")],
            },
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(50),
                    board.turn,
                ),
                "pv": [
                    chess.Move.from_uci("e2e4"),
                    chess.Move.from_uci("f5e4"),
                ],
            },
        ]


class TopMoveCaptureEngine:
    def analyse(self, board, limit, multipv):
        return [
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(100),
                    board.turn,
                ),
                "pv": [chess.Move.from_uci("e5d6")],
            },
        ]


class TopMoveRookCaptureEngine:
    def analyse(self, board, limit, multipv):
        return [
            {
                "score": chess.engine.PovScore(
                    chess.engine.Cp(100),
                    board.turn,
                ),
                "pv": [chess.Move.from_uci("e5d6")],
            },
        ]


class SacrificeTests(unittest.TestCase):
    def test_material_for_side(self) -> None:
        board = chess.Board()
        self.assertEqual(material_for_side(board, chess.WHITE), 4_000)

    def test_sacrifice_in_pv_measures_knight_for_pawn(self) -> None:
        board = chess.Board(
            "4k3/4p3/8/8/8/8/8/4K3 w - - 0 1"
        )
        board.set_piece_at(chess.F5, chess.Piece(chess.KNIGHT, chess.WHITE))
        pv = [chess.Move.from_uci("f5e7"), chess.Move.from_uci("e8e7")]
        self.assertEqual(sacrifice_in_pv(board, pv), 220)

    def test_sacrifice_in_pv_ignores_bishop_exchange(self) -> None:
        board = chess.Board(
            "2r1k3/8/2n5/8/B7/8/8/4K3 w - - 0 1"
        )
        pv = [chess.Move.from_uci("a4c6"), chess.Move.from_uci("c8c6")]
        self.assertEqual(sacrifice_in_pv(board, pv), 0)

    def test_sacrifice_in_pv_ignores_pawn_blunder(self) -> None:
        board = chess.Board(
            "4k3/8/8/5b2/8/8/4P3/4K3 w - - 0 1"
        )
        pv = [chess.Move.from_uci("e2e4"), chess.Move.from_uci("f5e4")]
        self.assertEqual(sacrifice_in_pv(board, pv), 100)

    def test_pawn_blunder_is_not_selected_without_top_or_attack(self) -> None:
        board = chess.Board(
            "4k3/8/8/5b2/8/8/4P3/4K3 w - - 0 1"
        )
        choice = choose_sacrifice(
            board,
            PawnBlunderEngine(),
            time_limit=0.1,
        )
        self.assertEqual(choice.move.uci(), "e1f1")

    def test_kingside_attack_is_recognized(self) -> None:
        board = chess.Board(
            "6k1/5p2/8/5N2/8/8/8/4K3 w - - 0 1"
        )
        board.set_piece_at(chess.H8, chess.Piece(chess.ROOK, chess.BLACK))
        pv = [
            chess.Move.from_uci("f5h6"),
            chess.Move.from_uci("h8h6"),
        ]
        self.assertTrue(is_kingside_attack(board, pv))

    def test_pawn_push_is_not_a_kingside_attack(self) -> None:
        board = chess.Board()
        pv = [
            chess.Move.from_uci("e2e4"),
            chess.Move.from_uci("e7e5"),
            chess.Move.from_uci("g1f3"),
            chess.Move.from_uci("g8f6"),
        ]
        self.assertFalse(is_kingside_attack(board, pv))

    def test_sacrifice_in_pv_ignores_unrelated_later_loss(self) -> None:
        board = chess.Board()
        pv = [
            chess.Move.from_uci("h2h4"),
            chess.Move.from_uci("e7e5"),
            chess.Move.from_uci("c2c4"),
            chess.Move.from_uci("g8f6"),
            chess.Move.from_uci("b1c3"),
            chess.Move.from_uci("f8b4"),
            chess.Move.from_uci("c3d5"),
            chess.Move.from_uci("f6d5"),
        ]
        self.assertEqual(sacrifice_in_pv(board, pv), 0)

    def test_h4_is_not_selected_as_a_sacrifice(self) -> None:
        board = chess.Board()
        choice = choose_sacrifice(
            board,
            OpeningFakeEngine(),
            time_limit=0.1,
        )
        self.assertEqual(choice.move.uci(), "e2e4")

    def test_knight_for_pawn_is_selected_as_a_sacrifice(self) -> None:
        board = chess.Board(
            "4k3/4p3/8/8/8/8/8/4K3 w - - 0 1"
        )
        board.set_piece_at(chess.F5, chess.Piece(chess.KNIGHT, chess.WHITE))
        choice = choose_sacrifice(
            board,
            KnightSacrificeEngine(),
            time_limit=0.1,
        )
        self.assertEqual(choice.move.uci(), "f5e7")
        self.assertEqual(choice.sacrifice_cp, 220)

    def test_stockfish_top_capture_is_selected_as_a_sacrifice(self) -> None:
        board = chess.Board(
            "4k3/8/3p4/4B3/8/8/8/4K3 w - - 0 1"
        )
        choice = choose_sacrifice(
            board,
            TopMoveCaptureEngine(),
            time_limit=0.1,
        )
        self.assertEqual(choice.move.uci(), "e5d6")
        self.assertEqual(choice.sacrifice_cp, 230)

    def test_stockfish_top_rook_capture_is_selected_as_a_sacrifice(self) -> None:
        board = chess.Board(
            "4k3/8/3r4/4B3/8/8/8/4K3 w - - 0 1"
        )
        choice = choose_sacrifice(
            board,
            TopMoveRookCaptureEngine(),
            time_limit=0.1,
        )
        self.assertEqual(choice.move.uci(), "e5d6")
        self.assertEqual(choice.sacrifice_cp, 170)

    def test_disallow_sacrifice_returns_stockfish_best_move(self) -> None:
        board = chess.Board(
            "4k3/4r3/8/8/8/8/4Q3/4K3 w - - 0 1"
        )
        choice = choose_sacrifice(
            board,
            FakeEngine(),
            time_limit=0.1,
            allow_sacrifice=False,
        )
        self.assertEqual(choice.move.uci(), "e2e7")
        self.assertEqual(choice.sacrifice_cp, 400)


class LichessApiTests(unittest.TestCase):
    def test_event_stream_uses_bot_api_endpoint(self) -> None:
        self.assertEqual(EVENT_STREAM_PATH, "/api/stream/event")

    def test_sacrifice_budget_is_within_configured_range(self) -> None:
        with patch("bot.random.randint", return_value=5):
            self.assertEqual(sacrifice_budget(4, 6), 5)

    def test_accepts_every_casual_standard_challenge(self) -> None:
        challenge = {
            "id": "abc",
            "rated": False,
            "variant": {"key": "standard"},
        }
        self.assertTrue(is_acceptable_casual_challenge(challenge))

    def test_rejects_rated_challenge(self) -> None:
        challenge = {
            "id": "abc",
            "rated": True,
            "variant": {"key": "standard"},
        }
        self.assertFalse(is_acceptable_casual_challenge(challenge))

    def test_rejects_unsupported_variant(self) -> None:
        challenge = {
            "id": "abc",
            "rated": False,
            "variant": {"key": "chess960"},
        }
        self.assertFalse(is_acceptable_casual_challenge(challenge))

    def test_game_color_accepts_player_name_when_id_is_missing(self) -> None:
        game = {
            "white": {"name": "Sacrifice-bot"},
            "black": {"name": "Opponent"},
        }
        self.assertEqual(game_color(game, "sacrifice-bot"), chess.WHITE)


if __name__ == "__main__":
    unittest.main()
