"""Text normalisation and the two language pipelines (FR-01, FR-03).

Indonesian: Sastrawi stopwords + Sastrawi stemmer.
English: NLTK-style stopword list + Snowball (Porter2) stemmer.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

import snowballstemmer
from Sastrawi.Stemmer.StemmerFactory import StemmerFactory
from Sastrawi.StopWordRemover.StopWordRemoverFactory import StopWordRemoverFactory

ID = "id"
EN = "en"

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Standard English stopword list (same set as NLTK's "english" corpus).
EN_STOPWORDS = frozenset(
    """
    i me my myself we our ours ourselves you your yours yourself yourselves he him his
    himself she her hers herself it its itself they them their theirs themselves what
    which who whom this that these those am is are was were be been being have has had
    having do does did doing a an the and but if or because as until while of at by for
    with about against between into through during before after above below to from up
    down in out on off over under again further then once here there when where why how
    all any both each few more most other some such no nor not only own same so than too
    very s t can will just don should now d ll m o re ve y ain aren couldn didn doesn
    hadn hasn haven isn ma mightn mustn needn shan shouldn wasn weren won wouldn
    app apps
    """.split()
)

ID_STOPWORDS = frozenset(StopWordRemoverFactory().get_stop_words()) | {"aplikasi", "app", "apk"}

_id_stemmer = StemmerFactory().create_stemmer()
_en_stemmer = snowballstemmer.stemmer("english")


def normalize(text: str) -> str:
    """Lowercase, strip accents, punctuation and emoji, collapse whitespace."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(_TOKEN_RE.findall(text))


def tokenize(text: str) -> list[str]:
    """Normalise then split into tokens. Single characters are dropped."""
    return [t for t in normalize(text).split() if len(t) > 1]


@lru_cache(maxsize=200_000)
def stem_id(token: str) -> str:
    return _id_stemmer.stem(token) or token


@lru_cache(maxsize=200_000)
def stem_en(token: str) -> str:
    return _en_stemmer.stemWord(token)


QUERY_STOPWORDS = ID_STOPWORDS | EN_STOPWORDS


def analyze(text: str, lang: str) -> list[str]:
    """Full pipeline for one language: tokenize, drop stopwords, stem."""
    if lang == ID:
        return [stem_id(t) for t in tokenize(text) if t not in ID_STOPWORDS]
    return [stem_en(t) for t in tokenize(text) if t not in EN_STOPWORDS]


def analyze_query(text: str, lang: str) -> list[str]:
    """Like `analyze`, but drops stopwords of both languages. A query runs through
    both pipelines (FR-04), so "jadi" must not match English docs and "and" must
    not match Indonesian ones."""
    stem = stem_id if lang == ID else stem_en
    return [stem(t) for t in tokenize(text) if t not in QUERY_STOPWORDS]


def doc_lang(bahasa: str) -> str:
    """FR-02: `id` stays Indonesian, everything else (en, unknown) is English."""
    return ID if (bahasa or "").strip().lower() == ID else EN
