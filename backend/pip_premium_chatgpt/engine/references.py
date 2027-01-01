"""Shared keyword normalization for feature and parts searches."""

from .catalog import tokens


NOISE = tokens(
    "front rear left right top bottom upper lower side center back main middle end view "
    "small large background overall shape colour color big photo setting section "
    "realistic match reference part detail silhouette visible wide tall architecture"
)


def keywords(text):
    return tokens(text) - NOISE
