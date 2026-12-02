"""Pure puzzle logic: no OpenCV, no windows, no camera. Only NumPy.

Vocabulary
----------
* tile id   : which piece of the original picture a tile is (0 = top-left piece).
* position  : a slot on the board, numbered row by row (0 = top-left slot).
* order     : list where order[position] = tile id currently in that slot.
              The puzzle is solved when order == [0, 1, 2, ..., N*N-1].
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

import numpy as np


# ----------------------------------------------------------------------------
# Small pure functions (easy to unit-test)
# ----------------------------------------------------------------------------
def split_image(image: np.ndarray, n: int) -> list[np.ndarray]:
    """Cut a square image into n*n tiles, row by row.

    If the size is not divisible by n, the few leftover pixels on the right and
    bottom edges are dropped so that every tile has exactly the same size.
    """
    if n < 1:
        raise ValueError("grid size must be >= 1")
    h, w = image.shape[:2]
    th, tw = h // n, w // n
    if th == 0 or tw == 0:
        raise ValueError(f"image {w}x{h} is too small for a {n}x{n} grid")
    return [image[r * th:(r + 1) * th, c * tw:(c + 1) * tw].copy()
            for r in range(n) for c in range(n)]


def is_solved(order: list[int]) -> bool:
    return all(tile == pos for pos, tile in enumerate(order))


def shuffle_order(n_tiles: int, rng: random.Random | None = None) -> list[int]:
    """Random permutation of range(n_tiles) that is guaranteed NOT solved.

    Any permutation is solvable here because the player swaps two arbitrary
    tiles (unlike the classic sliding 15-puzzle, which has parity constraints).
    """
    if n_tiles < 2:
        raise ValueError("need at least 2 tiles to shuffle")
    rng = rng or random.Random()
    order = list(range(n_tiles))
    while is_solved(order):          # re-shuffle in the (rare) identity case
        rng.shuffle(order)
    return order


def swap(order: list[int], a: int, b: int) -> list[int]:
    """Return a NEW order with positions a and b exchanged."""
    out = list(order)
    out[a], out[b] = out[b], out[a]
    return out


def tile_index_from_point(x: float, y: float, board_x: int, board_y: int,
                          board_size: int, n: int) -> int | None:
    """Board position under the point (x, y), or None if outside the board.

    The board is a square whose top-left corner is (board_x, board_y).
    """
    lx, ly = x - board_x, y - board_y
    if not (0 <= lx < board_size and 0 <= ly < board_size):
        return None
    cell = board_size / n
    col = min(int(lx // cell), n - 1)
    row = min(int(ly // cell), n - 1)
    return row * n + col


def compose(order: list[int], tiles: list[np.ndarray], n: int) -> np.ndarray:
    """Rebuild a full image from tiles placed according to `order`."""
    rows = [np.hstack([tiles[order[r * n + c]] for c in range(n)]) for r in range(n)]
    return np.vstack(rows)


# ----------------------------------------------------------------------------
# A small stateful wrapper used by the game
# ----------------------------------------------------------------------------
@dataclass
class Puzzle:
    image: np.ndarray                  # the solved picture (square)
    n: int = 3
    rng: random.Random | None = None
    tiles: list[np.ndarray] = field(init=False)
    order: list[int] = field(init=False)
    moves: int = field(init=False, default=0)

    def __post_init__(self) -> None:
        self.tiles = split_image(self.image, self.n)
        self.order = shuffle_order(self.n * self.n, self.rng)
        self.moves = 0

    @property
    def tile_size(self) -> int:
        return self.tiles[0].shape[0]

    def swap_positions(self, a: int, b: int) -> bool:
        """Swap two board positions. Returns True if a real move happened."""
        if a == b:
            return False
        self.order = swap(self.order, a, b)
        self.moves += 1
        return True

    def correct_count(self) -> int:
        return sum(1 for pos, tile in enumerate(self.order) if tile == pos)

    def is_solved(self) -> bool:
        return is_solved(self.order)

    def current_image(self) -> np.ndarray:
        return compose(self.order, self.tiles, self.n)

    def solved_image(self) -> np.ndarray:
        return compose(list(range(self.n * self.n)), self.tiles, self.n)
