"""Choose an engine-approved move that sacrifices the most material."""

from dataclasses import dataclass
from typing import Any

import chess
import chess.engine


PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}


@dataclass(frozen=True)
class MoveChoice:
    move: chess.Move
    evaluation_cp: int
    sacrifice_cp: int
    kingside_attack: bool


def material_for_side(board: chess.Board, side: chess.Color) -> int:
    """Return the standard material value belonging to one side."""
    return sum(
        PIECE_VALUES[piece.piece_type]
        for piece in board.piece_map().values()
        if piece.color == side
    )


def sacrifice_in_pv(board: chess.Board, pv: list[chess.Move]) -> int:
    """Measure the net material loss of the root move's piece."""
    if not pv:
        return 0

    root_side = board.turn
    root_move = pv[0]
    if root_move not in board.legal_moves:
        return 0

    root_piece_type = board.piece_type_at(root_move.from_square)
    if root_piece_type is None or root_piece_type == chess.KING:
        return 0

    captured_type = (
        chess.PAWN
        if board.is_en_passant(root_move)
        else board.piece_type_at(root_move.to_square)
    )
    captured_value = (
        PIECE_VALUES[captured_type]
        if captured_type is not None
        else 0
    )

    pv_board = board.copy(stack=False)
    pv_board.push(root_move)
    root_piece_square = root_move.to_square

    for move in pv[1:]:
        if move not in pv_board.legal_moves:
            break

        if pv_board.turn == root_side and move.from_square == root_piece_square:
            root_piece_square = move.to_square

        if (
            pv_board.turn != root_side
            and pv_board.is_capture(move)
            and move.to_square == root_piece_square
        ):
            net_sacrifice = PIECE_VALUES[root_piece_type] - captured_value
            return net_sacrifice if net_sacrifice >= 100 else 0

        pv_board.push(move)

    return 0


def top_move_sacrifice_cp(board: chess.Board, pv: list[chess.Move]) -> int:
    """Return the material imbalance of a top move's immediate capture."""
    if not pv:
        return 0

    root_move = pv[0]
    if root_move not in board.legal_moves:
        return 0

    root_piece_type = board.piece_type_at(root_move.from_square)
    captured_type = (
        chess.PAWN
        if board.is_en_passant(root_move)
        else board.piece_type_at(root_move.to_square)
    )
    if (
        root_piece_type is None
        or root_piece_type == chess.KING
        or captured_type is None
    ):
        return 0

    material_imbalance = abs(
        PIECE_VALUES[root_piece_type] - PIECE_VALUES[captured_type]
    )
    return material_imbalance if material_imbalance >= 100 else 0


def is_kingside_attack(board: chess.Board, pv: list[chess.Move]) -> bool:
    """Return whether the PV attacks a castled kingside king."""
    if not pv:
        return False

    root_move = pv[0]
    if root_move not in board.legal_moves:
        return False

    root_side = board.turn
    opponent_side = not root_side
    root_piece_type = board.piece_type_at(root_move.from_square)
    pv_board = board.copy(stack=False)

    for ply, move in enumerate(pv):
        if move not in pv_board.legal_moves:
            break
        pv_board.push(move)
        if (
            pv_board.is_check()
            and (root_piece_type != chess.PAWN or ply <= 2)
        ):
            return True

    if root_piece_type == chess.PAWN:
        return False

    opponent_king = pv_board.king(opponent_side)
    if opponent_king is None:
        return False

    king_file = chess.square_file(opponent_king)
    king_rank = chess.square_rank(opponent_king)
    if king_file not in (6, 7) or king_rank not in (0, 7):
        return False

    root_square = root_move.to_square
    return (
        abs(chess.square_file(root_square) - king_file) <= 2
        and abs(chess.square_rank(root_square) - king_rank) <= 2
    )


def score_to_cp(score: chess.engine.PovScore, side: chess.Color) -> int:
    """Convert an engine score from the root side's perspective to centipawns."""
    return score.pov(side).score(mate_score=100_000)


def choose_sacrifice(
    board: chess.Board,
    engine: chess.engine.SimpleEngine,
    *,
    time_limit: float,
    max_eval_loss_cp: int = 300,
    max_multipv: int = 20,
    allow_sacrifice: bool = True,
) -> MoveChoice:
    """Return the best sacrifice that stays within the evaluation-loss limit."""
    legal_moves = list(board.legal_moves)
    if not legal_moves:
        raise ValueError("Cannot choose a move from a terminal position")

    multipv = min(max_multipv, len(legal_moves))
    analyses: list[dict[str, Any]] = engine.analyse(
        board,
        chess.engine.Limit(time=time_limit),
        multipv=multipv,
    )
    if not analyses:
        raise RuntimeError("Stockfish returned no analysis")

    root_side = board.turn
    top_score = score_to_cp(analyses[0]["score"], root_side)
    top_pv = analyses[0].get("pv", [])
    top_move = top_pv[0] if top_pv else analyses[0].get("move")
    candidates: list[MoveChoice] = []

    for analysis in analyses:
        pv = analysis.get("pv", [])
        move = pv[0] if pv else analysis.get("move")
        if move is None or move not in legal_moves:
            continue

        evaluation = score_to_cp(analysis["score"], root_side)
        if evaluation < top_score - max_eval_loss_cp:
            continue

        actual_sacrifice_cp = sacrifice_in_pv(board, pv)
        potential_sacrifice_cp = (
            top_move_sacrifice_cp(board, pv)
            if move == top_move
            else 0
        )
        candidates.append(
            MoveChoice(
                move=move,
                evaluation_cp=evaluation,
                sacrifice_cp=max(
                    actual_sacrifice_cp,
                    potential_sacrifice_cp,
                ),
                kingside_attack=is_kingside_attack(board, pv),
            )
        )

    if not allow_sacrifice:
        return max(
            candidates,
            key=lambda candidate: candidate.evaluation_cp,
        )

    sacrifices = [
        candidate
        for candidate in candidates
        if candidate.sacrifice_cp > 0
        and (candidate.move == top_move or candidate.kingside_attack)
    ]
    if sacrifices:
        return max(
            sacrifices,
            key=lambda candidate: (
                candidate.sacrifice_cp,
                candidate.evaluation_cp,
            ),
        )

    return max(
        candidates,
        key=lambda candidate: candidate.evaluation_cp,
    )
