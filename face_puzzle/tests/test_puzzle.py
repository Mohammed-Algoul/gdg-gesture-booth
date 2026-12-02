import random

import numpy as np
import pytest

from puzzle import Puzzle, compose, is_solved, shuffle_order, split_image, swap, tile_index_from_point


def numbered_image(size=480, n=3):
    """Each tile filled with its own id, so we can check where tiles went."""
    img = np.zeros((size, size, 3), np.uint8)
    t = size // n
    for i in range(n * n):
        r, c = divmod(i, n)
        img[r * t:(r + 1) * t, c * t:(c + 1) * t] = i
    return img


@pytest.mark.parametrize("n", [2, 3, 4, 5, 6])
def test_shuffle_never_returns_solved(n):
    rng = random.Random(0)
    for _ in range(2000 if n == 2 else 300):     # n=2 has a 1/24 identity chance per shuffle
        order = shuffle_order(n * n, rng)
        assert not is_solved(order)
        assert sorted(order) == list(range(n * n))   # still a permutation


def test_shuffle_with_two_tiles_is_always_the_swap():
    for seed in range(50):
        assert shuffle_order(2, random.Random(seed)) == [1, 0]


def test_shuffle_rejects_single_tile():
    with pytest.raises(ValueError):
        shuffle_order(1)


def test_is_solved():
    assert is_solved([0, 1, 2, 3])
    assert not is_solved([1, 0, 2, 3])
    assert is_solved([])


def test_swap_returns_new_list_and_is_reversible():
    order = [0, 1, 2, 3]
    out = swap(order, 0, 3)
    assert out == [3, 1, 2, 0]
    assert order == [0, 1, 2, 3]                 # input untouched
    assert swap(out, 0, 3) == order


def test_split_and_compose_roundtrip():
    img = numbered_image(480, 3)
    tiles = split_image(img, 3)
    assert len(tiles) == 9 and all(t.shape == (160, 160, 3) for t in tiles)
    assert [int(t[0, 0, 0]) for t in tiles] == list(range(9))
    assert np.array_equal(compose(list(range(9)), tiles, 3), img)


def test_split_drops_remainder_pixels():
    tiles = split_image(np.zeros((100, 100, 3), np.uint8), 3)
    assert all(t.shape[:2] == (33, 33) for t in tiles)


@pytest.mark.parametrize("x,y,expected", [
    (100, 50, 0),          # top-left corner
    (399, 50, 2),          # top-right cell (board = x 100..399)
    (250, 200, 4),         # centre
    (100, 349, 6),         # bottom-left
    (399.9, 349.9, 8),     # very last pixel
    (99.9, 60, None),      # just left of the board
    (400, 60, None),       # right edge is exclusive
    (200, 49, None),       # above
    (200, 350, None),      # below
])
def test_tile_index_from_point(x, y, expected):
    assert tile_index_from_point(x, y, board_x=100, board_y=50, board_size=300, n=3) == expected


def test_tile_index_cell_boundaries():
    # board 0..300, n=3 -> cells of 100px: 99 -> col 0, 100 -> col 1
    assert tile_index_from_point(99.99, 0, 0, 0, 300, 3) == 0
    assert tile_index_from_point(100, 0, 0, 0, 300, 3) == 1
    assert tile_index_from_point(0, 200, 0, 0, 300, 3) == 6


def test_puzzle_moves_and_solving():
    p = Puzzle(numbered_image(480, 3), 3, random.Random(1))
    assert not p.is_solved()
    assert p.swap_positions(2, 2) is False and p.moves == 0       # same tile: no move
    while not p.is_solved():                                    # solve greedily
        pos = next(i for i, t in enumerate(p.order) if t != i)
        assert p.swap_positions(pos, p.order.index(pos))
    assert p.correct_count() == 9
    assert np.array_equal(p.current_image(), p.solved_image())
    assert np.array_equal(p.solved_image(), numbered_image(480, 3))
    assert 1 <= p.moves <= 8                                    # n*n-1 swaps always suffice
