"""Unit tests for app/services/text_stats.py.

Each test gives the code a small input whose right answer can be worked out by
hand, then checks the code agrees. Nothing here touches Gemini, the database or
the network, so the tests run anywhere, in well under a second, for nothing.

Run from the project root:  python -m pytest
"""

import pytest

from app.services.text_stats import (
    FALLBACK_GENRE,
    GENRES,
    MAX_GENRE_HITS,
    analyse,
    count_syllables,
    pick_genre,
)

# ---------------------------------------------------------------- syllables


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("cat", 1),
        ("rabbit", 2),
        ("banana", 3),
        ("cake", 1),  # silent trailing e
        ("the", 1),  # the silent-e rule must not take a word down to zero
        ("Moon", 1),  # capitals make no difference
        ("don't", 1),  # the apostrophe is dropped, not counted
    ],
)
def test_count_syllables_on_ordinary_words(word, expected):
    assert count_syllables(word) == expected


def test_count_syllables_never_returns_less_than_one():
    # "Anything said aloud takes at least one" - even a word with no vowels.
    assert count_syllables("hmm") == 1


# -------------------------------------------------------------- word counts


def test_analyse_counts_words_and_sentences():
    stats = analyse("The cat sat. The dog ran!")
    assert stats["word_count"] == 6
    assert stats["sentence_count"] == 2
    assert stats["syllable_count"] == 6


def test_numbers_are_not_words_and_apostrophes_do_not_split_them():
    # Zoë, doesn't, have, cats - the "3" is not a word.
    assert analyse("Zoë doesn't have 3 cats.")["word_count"] == 4


def test_curly_apostrophe_is_treated_like_a_straight_one():
    assert analyse("She can’t sleep.")["word_count"] == 3


def test_text_without_a_full_stop_is_one_sentence():
    assert analyse("a small brown bear")["sentence_count"] == 1


def test_repeated_punctuation_ends_one_sentence_not_several():
    assert analyse("Goodnight... Sleep well!!")["sentence_count"] == 2


def test_empty_text_returns_zeros_instead_of_raising():
    assert analyse("") == {
        "word_count": 0,
        "sentence_count": 1,
        "syllable_count": 0,
        "reading_seconds": 0,
        "reading_ease": 0.0,
        "grade_level": 0.0,
        "genre": FALLBACK_GENRE,
        "genre_hits": [],
    }


# ---------------------------------------------------- reading time and level


def test_reading_time_uses_the_read_aloud_rate():
    # 130 words at 130 words a minute is one minute.
    assert analyse("word " * 130)["reading_seconds"] == 60


def test_reading_ease_is_capped_at_100():
    # 3 words a sentence, 1 syllable a word:
    # 206.835 - 1.015 * 3 - 84.6 * 1 = 119.19, which is off the scale.
    assert analyse("The cat sat. The dog ran!")["reading_ease"] == 100.0


def test_reading_ease_is_floored_at_0():
    # One long word: 206.835 - 1.015 * 1 - 84.6 * 6 is far below zero.
    assert analyse("Unimaginability.")["reading_ease"] == 0.0


def test_grade_level_is_allowed_to_go_below_zero():
    # 0.39 * 3 + 11.8 * 1 - 15.59 = -2.62. Kept negative on purpose: it means
    # "easier than the scale goes".
    assert analyse("The cat sat. The dog ran!")["grade_level"] == -2.6


def test_longer_words_and_sentences_score_as_harder():
    easy = analyse("The cat sat. The dog ran.")
    hard = analyse(
        "Notwithstanding considerable meteorological uncertainty, the "
        "expedition continued deliberately towards the mountainous interior."
    )
    assert hard["reading_ease"] < easy["reading_ease"]
    assert hard["grade_level"] > easy["grade_level"]


# -------------------------------------------------------------------- genre


def test_genre_comes_from_the_words_in_the_story():
    genre, hits = pick_genre("A dragon lived in a castle with a wizard.")
    assert genre == "Fantasy"
    assert hits == ["dragon", "castle", "wizard"]  # in reading order


def test_story_with_no_genre_words_falls_back_to_bedtime():
    assert pick_genre("She yawned and closed her eyes.") == (FALLBACK_GENRE, [])


def test_a_word_inside_a_longer_word_does_not_count():
    # "starling" is not a star and "seal" is not the sea.
    assert pick_genre("A starling watched a seal.") == (FALLBACK_GENRE, [])


def test_plurals_count():
    assert pick_genre("Two dragons slept.")[0] == "Fantasy"


def test_theme_outweighs_background_words_in_the_story():
    # The story mentions the moon and a star (Space, 2 points). The reader
    # asked for a rabbit (Animals, 3 points for one theme word).
    genre, hits = pick_genre(
        "The moon rose and a star came out.", theme="a rabbit with a blanket"
    )
    assert genre == "Animals"
    assert hits == ["rabbit"]


def test_a_tie_goes_to_the_genre_listed_first():
    # One Animals word and one Fantasy word; Animals comes first in GENRES.
    assert GENRES.index("Animals") < GENRES.index("Fantasy")
    assert pick_genre("A cat met a dragon.")[0] == "Animals"


def test_no_more_than_five_hit_words_are_reported():
    _, hits = pick_genre("bear bird bunny cat cow deer dog duck")
    assert len(hits) == MAX_GENRE_HITS


def test_analyse_passes_the_theme_through_to_the_genre():
    stats = analyse("The moon rose and a star came out.", theme="a rabbit")
    assert stats["genre"] == "Animals"
    assert stats["genre_hits"] == ["rabbit"]
