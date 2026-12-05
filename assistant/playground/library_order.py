"""The library in Sefaria's order (Gil, 2026-12-05: "should have everything by
hierarchy ... look at the sefaria website to see the order of the books").

The texts folder is Sefaria's own export, but nothing in it says the order, so
every level sorted A to Z: Chasidut came first and the Torah read
Deuteronomy, Exodus, Genesis. This is Sefaria's table of contents as people
know it: the sections, the books of Tanakh, the six orders and their
tractates (one list serves Mishnah, Tosefta and both Talmuds), and the
commentary shelves after the text they are on. A name not listed keeps A to Z
after the listed ones at its level.
"""
from __future__ import annotations

_SEQUENCES = (
    # the sections, as Sefaria's front page lists them
    ("Tanakh", "Mishnah", "Tosefta", "Talmud", "Midrash", "Halakhah", "Kabbalah", "Liturgy",
     "Jewish Thought", "Tanaitic", "Chasidut", "Musar", "Responsa", "Second Temple", "Reference"),
    ("Torah", "Prophets", "Writings"),
    ("Genesis", "Exodus", "Leviticus", "Numbers", "Deuteronomy"),
    ("Joshua", "Judges", "I Samuel", "II Samuel", "I Kings", "II Kings", "Isaiah", "Jeremiah",
     "Ezekiel", "Hosea", "Joel", "Amos", "Obadiah", "Jonah", "Micah", "Nahum", "Habakkuk",
     "Zephaniah", "Haggai", "Zechariah", "Malachi"),
    ("Psalms", "Proverbs", "Job", "Song of Songs", "Ruth", "Lamentations", "Ecclesiastes", "Esther",
     "Daniel", "Ezra", "Nehemiah", "I Chronicles", "II Chronicles"),
    ("Bavli", "Yerushalmi"),
    ("Aggadah", "Halakhah"),
    ("Vilna Edition", "Lieberman Edition"),
    ("Mishneh Torah", "Shulchan Arukh", "Kitzur Shulchan Arukh", "Sifrei Mitzvot"),
    ("Seder Zeraim", "Seder Moed", "Seder Nashim", "Seder Nezikin", "Seder Kodashim", "Seder Tahorot",
     "Minor Tractates"),
    # the tractates, in the Mishnah's order
    ("Berakhot", "Peah", "Demai", "Kilayim", "Sheviit", "Terumot", "Maasrot", "Maaser Sheni", "Challah",
     "Orlah", "Bikkurim",
     "Shabbat", "Eruvin", "Pesachim", "Shekalim", "Yoma", "Sukkah", "Beitzah", "Rosh Hashanah", "Taanit",
     "Megillah", "Moed Katan", "Chagigah",
     "Yevamot", "Ketubot", "Nedarim", "Nazir", "Sotah", "Gittin", "Kiddushin",
     "Bava Kamma", "Bava Metzia", "Bava Batra", "Sanhedrin", "Makkot", "Shevuot", "Eduyot", "Avodah Zarah",
     "Pirkei Avot", "Avot", "Horayot",
     "Zevachim", "Menachot", "Chullin", "Bekhorot", "Arakhin", "Temurah", "Keritot", "Meilah", "Tamid",
     "Middot", "Kinnim",
     "Kelim", "Oholot", "Negaim", "Parah", "Tahorot", "Mikvaot", "Niddah", "Makhshirin", "Zavim",
     "Tevul Yom", "Yadayim", "Oktzim"),
)

_RANK: dict[str, int] = {}
for _seq in _SEQUENCES:
    for _i, _name in enumerate(_seq):
        _RANK.setdefault(_name.lower(), _i)

#: a work's name with what it is part of in front ("Mishnah Berakhot",
#: "Jerusalem Talmud Shekalim"): the tractate decides its place
_PREFIXES = ("mishnah ", "tosefta ", "jerusalem talmud ", "talmud ")

#: shelves of commentary come after the text, in this order
_SHELVES = ("targum", "rishonim", "acharonim", "modern commentary", "commentary", "guides")


def key(name: str) -> tuple:
    """Sort key for one name among its siblings: Sefaria's place, else after
    them A to Z; a commentary shelf after every text."""
    low = str(name).lower().strip()
    for i, shelf in enumerate(_SHELVES):
        if low.startswith(shelf):
            return (2, i, low)
    bare = low
    for p in _PREFIXES:
        if bare.startswith(p):
            bare = bare[len(p):]
            break
    bare = bare.split(" (")[0]                 # "Berakhot (Lieberman)" is Berakhot
    if bare in _RANK:
        return (0, _RANK[bare], low)
    return (1, 0, low)
