"""The logo of the app: a snake in the shape of an S. The icon and the device pictures both take it from here.

The outlines are in a square of 256 x 256, y pointing down, with the snake in the middle.
"""
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d

SIZE = 256
# the middle line from the tail to the neck, as bezier curves; the head goes straight on from there
LINE = [((52, 171), (94, 205), (176, 198), (173, 151)),
        ((173, 151), (169, 108), (67, 122), (65, 79)),
        ((65, 79), (63, 41), (106, 27), (133, 47))]
# half of the thickness along the neck and the head, 0 is the end of the middle line
HEAD = [(-50, 14.5), (-32, 15), (2, 25), (18, 23.5), (42, 14), (60, 8.5)]
NOSE = 13           # length of the part that is rounded off at the front
EYE = [(7, 18.5), (31, 13), (29, 6.5), (13, 8)]
TAIL = 150          # length of the part that gets thinner


def _middle_line():
    t = np.linspace(0, 1, 200)[:, None]
    points = np.vstack([(1 - t) ** 3 * a + 3 * t * (1 - t) ** 2 * b + 3 * t * t * (1 - t) * c + t ** 3 * d
                        for a, b, c, d in np.array(LINE, float)])
    ahead = points[-1] - points[-2]
    ahead /= np.linalg.norm(ahead)
    points = np.vstack([points, points[-1] + ahead * HEAD[-1][0]])
    along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    even = np.r_[np.linspace(0, along[-1] - NOSE, 220), along[-1] - NOSE * (1 - np.sin(np.linspace(.04, 1, 24) * np.pi / 2))]
    line = np.c_[np.interp(even, along, points[:, 0]), np.interp(even, along, points[:, 1])]
    return line, even, along[-2], points[-2], ahead


def _round_corners(points, radius):
    """A closed shape with its corners rounded."""
    points, result = np.array(points, float), []
    for a, b, c in zip(np.roll(points, 1, 0), points, np.roll(points, -1, 0)):
        to_a, to_c = np.linalg.norm(a - b), np.linalg.norm(c - b)
        start, end = b + (a - b) / to_a * min(radius, to_a / 2), b + (c - b) / to_c * min(radius, to_c / 2)
        result += [(1 - t) ** 2 * start + 2 * t * (1 - t) * b + t * t * end for t in np.linspace(0, 1, 8)]
    return np.array(result)


def _clockwise(shape, yes):
    x, y = shape.T
    return shape if (np.sum(x * np.roll(y, -1) - y * np.roll(x, -1)) > 0) == yes else shape[::-1]


def outlines():
    """The snake and its two eyes. The eyes run the other way round, which makes them holes."""
    line, along, neck, end, forwards = _middle_line()
    x, half = np.array(HEAD, float).T
    thickness = PchipInterpolator(x, half)(np.clip(along - neck, x[0], x[-1]))
    thickness *= .08 + .92 * np.sin(np.clip(along / TAIL, 0, 1) * np.pi / 2)
    thickness *= np.sqrt(np.clip(1 - np.clip((along - neck - x[-1] + NOSE) / NOSE, 0, 1) ** 2, 0, 1))
    ahead = np.gradient(line, along, axis=0)
    ahead /= np.linalg.norm(ahead, axis=1)[:, None]
    side = np.c_[-ahead[:, 1], ahead[:, 0]] * thickness[:, None]
    sideways = np.array([-forwards[1], forwards[0]])
    eyes = [_round_corners([end + forwards * a + sideways * b * s for a, b in EYE], 1.6) for s in (1, -1)]
    snake = gaussian_filter1d(np.vstack([line + side, (line - side)[::-1]]), 1.6, axis=0, mode="wrap")
    shapes = [_clockwise(snake, True)] + [_clockwise(eye, False) for eye in eyes]
    middle = (shapes[0].min(0) + shapes[0].max(0)) / 2
    return [shape - middle + SIZE / 2 for shape in shapes]


def svg(colour, scale=1.0):
    path = "".join("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in shape) + "Z" for shape in outlines())
    return f'<path fill="{colour}" transform="translate(128 128) scale({scale}) translate(-128 -128)" d="{path}"/>'


def write_header(path):
    """The same outlines for the renderer, 1 unit high, with the middle at 0, 0 and y pointing up."""
    shapes = outlines()
    width, height = np.ptp(shapes[0], axis=0)
    with open(path, "w") as f:
        print("// Written by logo.py.\n#pragma once", file=f)
        print(f"static const float LOGO_WIDTH = {width / height:.5f}f;", file=f)
        for name, shape in zip(("SNAKE", "EYE_1", "EYE_2"), shapes):
            points = ", ".join(f"{{{(x - 128) / height:.5f}f, {(128 - y) / height:.5f}f}}" for x, y in shape)
            print(f"static const float LOGO_{name}[][2] = {{{points}}};", file=f)
