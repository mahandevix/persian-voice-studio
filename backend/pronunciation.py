import re
import unicodedata


WORD = re.compile(r"[\w\u0300-\u036f\u064b-\u065f\u0670\u200c]+")
LATIN_WITH_PERSIAN_SUFFIX = re.compile(r"([a-zA-Z][a-zA-Z0-9]*)(\u200c?(?:[یي]|ها|ها[یي]|ها[یي][یي]))")
PERSIAN_LETTERS = str.maketrans("يك", "یک")


def word_key(word):
    return unicodedata.normalize("NFC", word).translate(PERSIAN_LETTERS).casefold()


def apply_pronunciations(text, entries):
    replacements = {entry["id"]: entry["pronunciation"] for entry in entries}
    if not replacements:
        return text

    def replace(match):
        word = match[0]
        pronunciation = replacements.get(word_key(word))
        if pronunciation is not None:
            return pronunciation
        suffixed = LATIN_WITH_PERSIAN_SUFFIX.fullmatch(word)
        if suffixed:
            base, suffix = suffixed.groups()
            return replacements.get(word_key(base), base) + suffix
        return word

    return WORD.sub(replace, text)
