"""An answer in another language: written in English, then put into Hebrew, or
any other language, around what must not change.

Left to write Hebrew itself, or to translate a whole answer, a local model
moved Friday to Thursday, mixed in other alphabets and missed a clash it finds
when asked in English (2026-12-21). So names, days and times are taken out by
code, each leaves a mark, only the words between them are translated, and the
marks must come back whole and in the same order. Anything else is not shown:
the English answer is."""
from __future__ import annotations

import re

from assistant.features.ask import model as _model
from assistant.features.ask import settings as _settings
from assistant.features.ask.question import HEBREW_MONTHS as _MONTHS

HEBREW = re.compile(r"[\u0590-\u05ff]")
_DAYS = {"monday": "\u05e9\u05e0\u05d9", "tuesday": "\u05e9\u05dc\u05d9\u05e9\u05d9", "wednesday": "\u05e8\u05d1\u05d9\u05e2\u05d9",
         "thursday": "\u05d7\u05de\u05d9\u05e9\u05d9", "friday": "\u05e9\u05d9\u05e9\u05d9", "saturday": "\u05e9\u05d1\u05ea",
         "sunday": "\u05e8\u05d0\u05e9\u05d5\u05df"}
_D, _M = "|".join(_DAYS), "|".join(_MONTHS)
_DAY = re.compile(rf"\b(?:(?P<d>{_D}),?\s+)?(?:(?P<n>\d{{1,2}})\s+(?P<m>{_M})|(?P<m2>{_M})\s+(?P<n2>\d{{1,2}}))(?:,?\s+(?P<y>20\d\d))?\b"
                  rf"|\b(?P<only>{_D})\b", re.I)
_T = r"\d{1,2}:\d\d"
_SPAN = re.compile(rf"\b(?:from\s+)?({_T})\s*(?:to|until|till|-|\u2013)\s*({_T})|\bbetween\s+({_T})\s+and\s+({_T})|({_T})", re.I)
_MARK = re.compile(r"\[#(\d+)\]")
#: the letters each alphabet may use; any other letter is a word left in another one
SCRIPTS = {"hebrew": "\u0590-\u05ff", "arabic": "\u0600-\u06ff", "cyrillic": "\u0400-\u04ff",
           "latin": "A-Za-z\u00c0-\u024f"}
#: written right to left: the answer starts with a right-to-left mark
RTL = {"hebrew", "arabic"}
_FOREIGN = {k: re.compile(rf"[^\W\d_{v}]") for k, v in SCRIPTS.items()}
_OWN = {k: re.compile(rf"[{v}]") for k, v in SCRIPTS.items()}

ASK_HEBREW = ("Translate to everyday Hebrew, as a friend would write it to one person. Marks like [#1] stand for a name, a day or "
              "a time: copy every mark exactly, once each, in the same order, and never explain them. Every other word must be in "
              "Hebrew letters. Write only the translation.")
_ENGLISH_WORDS = set("""what whats what's when where which who how do does did is are am was were have has had i i'm my me
the a an any anything free today tomorrow yesterday week weekend month can could should will would on in at for to and or
next this last busy due left there it of from with about after before morning afternoon evening tonight monday tuesday
wednesday thursday friday saturday sunday time much many hours""".split())


def script_of(text: str) -> str:
    """The alphabet a text is written in, by its letters: hebrew, arabic, cyrillic or latin."""
    counts = {k: len(_OWN[k].findall(text)) for k in SCRIPTS}
    best = max(counts, key=counts.get)
    return best if counts[best] else "latin"


#: everyday words of the other languages written in plain Latin letters (German, French, Spanish,
#: Italian, Portuguese, Dutch): "Was habe ich morgen?" has no accent to give it away
_OTHER_WORDS = set("""ich habe hab ist und wann wie wo mein meine meinen der die das den dem ein eine morgen heute gestern
nicht noch bin hast termin woche je j'ai j ai qu'est qu est ce que quoi quand quel quelle est le la les mon ma mes demain
aujourd'hui hier semaine rien suis tengo tienes hoy ayer cuando cual donde mi mis el los las semana tengo nada esta estoy
cosa che ho hai domani oggi ieri settimana sono mio mia tenho hoje ontem semana meu minha wat heb heeft vandaag gisteren
week mijn ik""".split())


def is_english(text: str) -> bool:
    """Written in English? Plain Latin letters, unless its everyday words are
    another language's: most of what is typed here is short English ("hello",
    "todos?"), and each one sent for translation would cost a model call."""
    if script_of(text) != "latin" or re.search(r"[\u00c0-\u024f\u00bf\u00a1]", text):
        return False
    words = re.findall(r"[a-z']+", text.lower())
    other = sum(w in _OTHER_WORDS and w not in _ENGLISH_WORDS for w in words)
    english = sum(w in _ENGLISH_WORDS for w in words)
    # two of its everyday words at least as many as the English ones: "Was habe ich am Dienstag?"
    # has "was" and "am", English words too, and was answered as English (2026-12-22)
    return not (other and (other > english or (other >= 2 and other >= english)))


def ask_into(language: str) -> str:
    """The translator's instructions, for any language: as for Hebrew, the
    marks are copied and everything else is written in it."""
    return (f"Translate to everyday {language}, as a friend would write it to one person. Marks like [#1] stand for a "
            "name, a day or a time: copy every mark exactly, once each, in the same order, and never explain them. "
            "Write only the translation.")


def ask_into_plain(language: str) -> str:
    return f"Translate to everyday {language}, as a friend would write it to one person. Write only the translation."


#: what a second try is told, by what was wrong with the first
AGAIN = {"a name, day or time was not in its place": "Copy every [#n] mark exactly, once each, in the same order.",
         "a number changed": "Copy every number exactly as it is.",
         "a word was left in another language": "Every word in the one language asked for, in its own letters only: no "
                                                "words or letters from any other language.",
         "it said more than the answer": "Translate only what is there; add nothing."}
#: with nothing taken out: told about marks it had none of, it wrote "[#1]" in (2026-12-22)
ASK_HEBREW_PLAIN = ("Translate to everyday Hebrew, as a friend would write it to one person. Every word must be in Hebrew "
                    "letters. Write only the translation.")


def _day(m) -> str:
    if m["only"]:
        name = _DAYS[m["only"].lower()]
        return name if name == _DAYS["saturday"] else "\u05d9\u05d5\u05dd " + name
    day = _DAYS.get((m["d"] or "").lower(), "")
    out = (("" if day == _DAYS["saturday"] else "\u05d9\u05d5\u05dd ") + day + ", ") if day else ""
    return out + f"{int(m['n'] or m['n2'])} \u05d1{_MONTHS[(m['m'] or m['m2']).lower()]}" + (f" {m['y']}" if m["y"] else "")


def _time(m) -> str:
    a, b = (m[1], m[2]) if m[1] else (m[3], m[4])
    return f"{a}\u2013{b}" if a else m[5]


def lock(text: str, names, days: bool = True) -> tuple[str, list[str]]:
    """The text with a mark for every name, day, time and number, and what each
    stands for; a day already as Hebrew writes it. Without `days` they are left
    to the translation: put into another language they are written in it."""
    kept: list[str] = []

    def mark(said: str) -> str:
        kept.append(said)
        return f"[#{len(kept)}]"
    names = [re.escape(n) for n in sorted({str(n) for n in names if len(str(n).strip()) > 1}, key=len, reverse=True)]
    parts = [rf"(?P<name>(?<!\w)(?:{'|'.join(names)})(?!\w))"] if names else []
    # a bare number too: "3-hour" came back as the word for three, and the check refused it (2026-12-22)
    every = re.compile("|".join([*parts, *([rf"(?P<day>{re.sub(r'[?]P<[^>]+>', '?:', _DAY.pattern)})"] if days else []),
                                 rf"(?P<time>{re.sub(r'(?<!.)[(](?![?])', '(?:', _SPAN.pattern)})",
                                 r"(?P<num>(?<![\w#])\d+(?:[.,]\d+)?(?!\w))"]), re.I)

    def one(m) -> str:
        got = m[0]
        if names and m["name"]:
            return mark(f"\u2068{got}\u2069")
        if days and m["day"]:
            return mark(_day(_DAY.fullmatch(got)))
        if m["num"]:
            return mark("\u2068" + got + "\u2069")
        return mark("\u2068" + _time(_SPAN.fullmatch(got)) + "\u2069")
    text = re.sub("[\u200e\u200f\u2066-\u2069]", "", text)
    return every.sub(one, text), kept


def _kind(kept: str) -> str:
    """What a mark stands for, from what it holds: a day (written in Hebrew, no
    isolates), a time, a number, or a name."""
    if not kept.startswith("\u2068"):
        return "day"
    inner = kept.strip("\u2068\u2069")
    if re.fullmatch(r"\d{1,2}:\d\d(?:\u2013\d{1,2}:\d\d)?", inner):
        return "time"
    return "num" if re.fullmatch(r"\d+(?:[.,]\d+)?", inner) else "name"


#: the languages a question in Latin letters is told apart by, each by its everyday words
_LATIN = {k: set(v.split()) for k, v in {
    "German": "ich habe hab ist und wann wie wo wer was mein meine meinen der die das den dem ein eine morgen heute gestern nicht noch bin "
              "hast termin woche gibt es im am nächste nächsten zu",
    "French": "je j'ai qu'est qu est ce que quoi quand quel quelle quels le la les mon ma mes demain aujourd'hui hier semaine rien suis "
              "y a t il un une du des dans et prochaine prochain ai en tâches taches",
    "Spanish": "tengo tienes hoy ayer cuando cuándo cual cuál donde dónde mi mis el los las semana nada esta estoy qué que hay un una en "
               "del y mañana próximo próxima mes debería alguna algún",
    "Italian": "cosa che ho hai domani oggi ieri settimana sono mio mia il la quando c'è un una prossima prossimo mese di e",
    "Portuguese": "tenho hoje ontem meu minha amanhã semana o a os as que quando um uma em no na próxima próximo mês há e do da",
    "Dutch": "wat heb heeft vandaag gisteren mijn ik morgen de het een wanneer is er volgende week en op"}.items()}
#: letters and marks only one of them writes: they settle it, whatever the words are
_ONLY = (("Spanish", "¿¡ñ"), ("Portuguese", "ãõ"), ("German", "ßäö"), ("Turkish", "ğış"), ("French", "œêîû"))
# what `is_english` goes by knows them too, but the short ones and the English one ("hay")
_OTHER_WORDS |= {w for said in _LATIN.values() for w in said if len(w) > 2} - {"hay"}


def language_of(text: str) -> str:
    """The language a question is in, by name ("German"), or "" when it cannot
    be told. Named, because given the question itself to say which language,
    the translator translated the QUESTION in place of the answer: "What do I
    have on Tuesday?" came back for a whole answer (T27 bench, 2026-12-22)."""
    script = script_of(text)
    if script != "latin":
        return {"hebrew": "Hebrew", "arabic": "Arabic", "cyrillic": "Russian"}.get(script, "")
    words = re.findall(r"[a-zà-ÿ']+", text.lower())
    # "¿Hay alguna fiesta judía en el próximo mes?" was answered in French: "mes" is a word of both (2026-12-25)
    for lang, letters in _ONLY:
        if any(c in letters for c in text.lower()):
            return lang
    score = {lang: sum(w in said for w in words) for lang, said in _LATIN.items()}
    best = max(score, key=score.get)
    return best if score[best] else ""


def unlock(said: str, marked: str, kept: list[str], script: str = "hebrew") -> tuple[str, str]:
    """(the translated answer, "") or ("", what is wrong with it). `script` is
    the alphabet it must be written in."""
    said = said.strip()
    got, want = _MARK.findall(said), _MARK.findall(marked)
    # each once, and names in their order, times in theirs: "move [A] to [B]" swapped is another
    # meaning. Of different kinds they may change places, as the language's order puts them:
    # "a [2]-hour [Yoga] event" is "an event [Yoga] of [2] hours" in Hebrew, and requiring the
    # English order threw away right translations (T27 bench, 2026-12-22)
    if sorted(got) != sorted(want) or any([m for m in got if _kind(kept[int(m) - 1]) == k] !=
                                          [m for m in want if _kind(kept[int(m) - 1]) == k] for k in ("name", "time", "num", "day")):
        return "", "a name, day or time was not in its place"
    bare = _MARK.sub(" ", said)
    if sorted(re.findall(r"\d+", bare)) != sorted(re.findall(r"\d+", _MARK.sub(" ", marked))):
        return "", "a number changed"
    if script != "latin" and (_FOREIGN[script].search(bare) or not _OWN[script].search(bare)):
        return "", "a word was left in another language"
    if script == "latin" and _FOREIGN["latin"].search(bare):
        return "", "a word was left in another language"
    if len(bare) > 3 * len(_MARK.sub(" ", marked)) + 40:
        return "", "it said more than the answer"
    back = _MARK.sub(lambda m: kept[int(m[1]) - 1], said)
    return ("\u200f" + back.replace("\n", "\n\u200f") if script in RTL else back), ""


# ================================================================ an answer, translated
#: tries at a translation before the English is kept; a second try is told what was wrong
INTO_TRIES = 2
RETRY_TEMPERATURE = 0.6


#: "... in Hebrew" said in another language: written by the model itself it came out half Thai (2026-12-22)
_IN_HEBREW = re.compile(r"\b(?:in|into) hebrew\b|\u05d1\u05e2\u05d1\u05e8\u05d9\u05ea", re.I)


def target(s: dict, asked: str) -> tuple[str, str] | None:
    """The language the English answer is put into, as (words for the
    translator, its alphabet), or None when it stays English. "Answers in":
    English, Hebrew, or the question's own language (Gil, 2026-12-21: "keep
    events and that kind of stuff as is and only translate around it")."""
    tongue = s.get("tongue", "same")
    if tongue == "english":
        return None
    if tongue in _settings.SCRIPT_OF:
        return _settings.TONGUES[tongue], _settings.SCRIPT_OF[tongue]
    if tongue == "hebrew" or HEBREW.search(asked) or _IN_HEBREW.search(asked):
        return "Hebrew", "hebrew"
    if is_english(asked):
        return None
    # asked in German it wrote Zahnarzt for their Dentist, told not to or not (2026-12-22); and given
    # the question to say the language, it translated the question (T27 bench): named, when it can be
    named = language_of(asked)
    if named:
        return named, script_of(asked)
    return f'the language this sentence is written in (it is only an example, never translate it): "{" ".join(asked.split())[:200]}"', \
        script_of(asked)


#: Who puts the English answer into each language: the best on the T27 bench
#: first (300 answers per language, every name, time and number kept), then the
#: next. The answering model writes the English whatever it is; the language's
#: own best translates it (Gil, 2026-12-22: "whatever model is best per
#: translation configuration"). A language not here, or none of its list
#: installed with room on a card, is translated by the answering model.
#: Measured 2026-12-22 (the same answers per language, seeded; ok = every name,
#: time and number in place): Hebrew gemma4 287/300 vs qwen3:14b 258/300, and
#: on the first 100 95 vs 85. Spanish 93 vs 98, German 97 vs 99, French 97 vs
#: 100, Russian 96 vs 96: there the answering model (qwen3) stays.
INTO_BEST: dict[str, tuple[str, ...]] = {"hebrew": ("gemma4:12b", "qwen3:14b")}


def into_model(cfg, language: str, model: str, have=None, blocked=None) -> str:
    """The model that translates into `language` ("Hebrew", "German"...): its
    best installed one with room on a card, else `model`, the one answering."""
    best = INTO_BEST.get(language.lower(), ())
    if not best or (model in best[:1]):
        return model
    have = _model.installed(cfg) if have is None else have
    blocked = blocked or (lambda m: _model.no_room(cfg, m))
    for m in best:
        if m == model:
            return model
        if m in have and not blocked(m):
            return m
    return model


def into(cfg, s: dict, asked: str, model: str, call, have=None, blocked=None):
    """How the English answer is put into the language wanted, or None when it stays English."""
    goal = target(s, asked)
    if goal is None:
        return None
    by = into_model(cfg, goal[0], model, have, blocked) if s.get("model", "auto") == "auto" else model
    return lambda text, names: translated(cfg, by, call, text, names, *goal)


_SHORT_MONTH = re.compile(r"\b(\d{1,2}) (Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b")
_SHORT_DAY = re.compile(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?= \d)")


def _in_full(text: str) -> str:
    """The app's own short sentence, spelt out: "9 events, 27 Dec to 2 Jan" lost its months in Hebrew (2026-12-26)."""
    text = _SHORT_MONTH.sub(lambda m: f"{m[1]} {next(x for x in _MONTHS if x.startswith(m[2].lower())).title()}", text)
    text = _SHORT_DAY.sub(lambda m: next(x for x in _DAYS if x.startswith(m[1].lower())).title(), text)
    return re.sub(r"^(\d+) (events?|to-dos?|free times?),", lambda m: f"There {'is' if m[1] == '1' else 'are'} {m[1]} {m[2]},", text)


def translated(cfg, model: str, call, text: str, names, language: str, script: str) -> str:
    """The answer in `language` around its names, times and numbers (`tongue`;
    for Hebrew its days too), in one call, tried once more afresh told what was
    wrong; "" when it never comes out right, and then the English stays."""
    he = script == "hebrew" and language == "Hebrew"
    marked, kept = lock(_in_full(text), names, days=he)
    if he:
        system = ASK_HEBREW if kept else ASK_HEBREW_PLAIN
    else:
        system = ask_into(language) if kept else ask_into_plain(language)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": marked}]
    for n in range(INTO_TRIES):
        payload = _model.payload(model, messages, max(200, _model.tokens(marked) * 3), None, _model.context(cfg, model))
        # the first as written; again at 0 it wrote the same Thai letters word for word (2026-12-22)
        payload["options"]["temperature"] = 0 if n == 0 else RETRY_TEMPERATURE
        said = str(call(cfg, payload).get("content") or "")
        got, wrong = unlock(said, marked, kept, script)
        if got and " ".join(got.split()).strip("\u200f") == " ".join(text.split()):
            return ""                              # "translated" into English: nothing to swap in
        if got:
            return got
        # afresh, told what went wrong: shown its own wrong answer it copied it word for word (2026-12-22)
        messages = [messages[0], {"role": "user", "content": marked + "\n\n(" + AGAIN.get(wrong, wrong) + ")"}]
    return ""


def names_in(found: list, card) -> list[str]:
    """Every name the answer may say, from what the look-ups and the list
    returned, never guessed from the text: these are never translated."""
    out: list[str] = []
    for _name, _args, result in found:
        for r in result.get("rows") or []:
            out += [str(r.get(k)) for k in ("title", "timer", "what", "first", "second", "list", "calendar", "tag") if r.get(k)]
            out += [str(x) for x in (r.get("tags") or []) if x]
    for g in (card or {}).get("groups") or [] if (card or {}).get("kind") != "free" else []:       # its rows are called "Free"
        out += [str(x) for x in g.get("tags") or [] if x]
        out += [str(r.get("title")) for r in g.get("rows") or [] if r.get("title")]
    return list(dict.fromkeys(out))
