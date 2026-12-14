# Sacrifice-bot

A Python Lichess bot that searches multiple Stockfish 19 moves and chooses the
largest material sacrifice that remains within a configurable evaluation-loss
limit. It does not choose a move merely because it sacrifices material; it
rejects candidates that are worse than Stockfish's top move by more than the
configured limit.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/install_stockfish.py
```

The installer downloads the official `sf_19` release asset for your platform,
checks the release-provided SHA-256 digest, and installs the binary at
`engine/stockfish`.

## Configure

Copy `.env.example` to `.env` and add a fresh Lichess OAuth token. The token
must have the `bot:play` scope. Keep `.env` private.

The main knobs are:

- `MAX_EVAL_LOSS_CP`: maximum allowed loss from Stockfish's top move
  (default: 300 centipawns)
- `MOVE_TIME_SECONDS`: maximum engine time per move (default: 1 second)
- `MAX_MULTIPV`: number of engine candidates to compare (default: 20)
- `SACRIFICE_MIN_PER_GAME`: minimum sacrifices in a game (default: 4)
- `SACRIFICE_MAX_PER_GAME`: maximum sacrifices in a game (default: 6)

A sacrifice is considered meaningful only when it is either Stockfish's
top move or it creates a kingside attack. Bishop exchanges and pawn blunders
without either signal are ignored.

At the start of each game, the bot randomly chooses a target between these
limits. Once it reaches that target, it uses Stockfish's best move for the
rest of the game.

## Upgrade the Lichess account

Bot account upgrade is permanent. After upgrading, the account cannot play
normal Lichess games and can only participate in bot games.

```bash
python scripts/upgrade_bot_account.py --yes
```

The script reads `LICHESS_TOKEN` from the environment or `.env`. It does not
print or store the token.

## Run

```bash
python bot.py
```

The bot automatically accepts every casual standard Lichess challenge. Rated
and unsupported-variant challenges are ignored. The bot streams games and
sends moves through the Lichess Bot API.
