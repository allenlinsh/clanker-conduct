"""One worked example. Replace SCENES with the chapters for your topic."""

from manimlib import Dot, DOWN, FadeIn, Line, RIGHT, Text, UP, VGroup


def point(value):
    return (value - 5) * 0.95 * RIGHT


def label(text, size=34, color="#f5f0e6"):
    return Text(text, font="sans-serif", font_size=size).set_color(color)


def marker(value, name, color, side):
    dot = Dot(point(value), radius=0.12).set_color(color)
    return VGroup(dot, label(name, color=color).next_to(dot, side, buff=0.22))


def mean(scene):
    data, average, ink = "#63d9cc", "#ffc66c", "#b0bac8"
    axis = Line(point(0), point(10), color=ink, stroke_width=2)
    scene.add(label("Why does the mean move?", size=49).shift(2.4 * UP), axis)
    for value in range(0, 11, 2):
        tick = Line(point(value) + 0.07 * DOWN, point(value) + 0.07 * UP, color=ink)
        scene.add(tick, label(str(value), 26).move_to(point(value) + 1.15 * DOWN))

    fixed = marker(2, "first", data, UP)
    moving = marker(6, "second", data, UP)
    middle = marker(4, "mean", average, DOWN)
    scene.cue(0)
    scene.play(FadeIn(fixed), FadeIn(moving), run_time=0.3)
    scene.cue(0, "a mean of four")
    scene.play(FadeIn(middle), run_time=0.3)
    scene.cue(0, "Change six")
    scene.play(moving.animate.shift(point(10) - point(6)), run_time=0.45)
    scene.cue(0, "The mean moves")
    scene.play(middle.animate.shift(point(6) - point(4)), run_time=0.45)


SCENES = {"mean": mean}
