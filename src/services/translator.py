"""Accurate EN↔RU translation with Discord/gaming terminology."""

from __future__ import annotations

import re

from deep_translator import GoogleTranslator


# Known Discord phrases → natural Russian (applied as placeholders before Google)
PHRASES_EN_RU: list[tuple[re.Pattern, str]] = [
    (
        re.compile(r"\bdo\s+not\s+ping\s+staff\s+in\s+tickets?\b", re.I),
        "Не пингуйте персонал в тикетах",
    ),
    (
        re.compile(r"\balso\s+do\s+not\s+ping\s+staff\s+in\s+tickets?\b", re.I),
        "Также не пингуйте персонал в тикетах",
    ),
    (
        re.compile(r"\bdon'?t\s+ping\s+(?:us|staff|mods?|admins?)\b", re.I),
        "не пингуйте персонал",
    ),
    (
        re.compile(r"\bdo\s+not\s+ping\s+staff\b", re.I),
        "Не пингуйте персонал",
    ),
    (
        re.compile(r"\bno\s+ping(?:ing)?\s+staff\b", re.I),
        "Не пингуйте персонал",
    ),
    (
        re.compile(r"\bplease\s+note\s+ticket\s+reply\s+times?\s+are\s+long\b", re.I),
        "учтите, что ответ в тикетах занимает много времени",
    ),
    (
        re.compile(r"\bplease\s+be\s+patient\s+with\s+our\s+staff\b", re.I),
        "проявите терпение к нашему персоналу",
    ),
    (
        re.compile(r"\bwe\s+will\s+get\s+to\s+you\s+when\s+we\s+get\s+to\s+you\b", re.I),
        "мы ответим вам, когда сможем",
    ),
    (
        re.compile(r"\band\s+don'?t\s+ping\s+us\b", re.I),
        "и не пингуйте нас",
    ),
    (
        re.compile(r"\bthank\s+you\b", re.I),
        "Спасибо",
    ),
]

PHRASES_RU_EN: list[tuple[re.Pattern, str]] = [
    (
        re.compile(r"\bне\s+пингуйте\s+персонал\s+в\s+тикетах\b", re.I),
        "Do not ping staff in tickets",
    ),
    (
        re.compile(r"\bне\s+пингуйте\s+персонал\b", re.I),
        "Do not ping staff",
    ),
]

# Fix typical Google mistakes after translation
FIXUPS_RU = [
    (re.compile(r"не\s+проверяйте\s+персоналк[уиае]?", re.I), "не пингуйте персонал"),
    (re.compile(r"не\s+проверяйте\s+персонал", re.I), "не пингуйте персонал"),
    (re.compile(r"персоналк[аиуе]", re.I), "персонал"),
    (re.compile(r"\bв\s+билетах\b", re.I), "в тикетах"),
    (re.compile(r"\bбилет(?:ы|ов|ах)\b", re.I), "тикеты"),
    (re.compile(r"не\s+пинговать\s+персонал\s+в\s+тикет(?:ы|ах)", re.I), "не пингуйте персонал в тикетах"),
    (re.compile(r"не\s+пинговать\s+персонал", re.I), "не пингуйте персонал"),
]


class TranslatorService:
    def __init__(self):
        self._cache: dict[tuple[str, str, str], str] = {}
        self.last_error: str | None = None

    def translate(self, text: str, source: str = "en", target: str = "ru") -> str:
        text = self._clean(text or "")
        if not text or len(text) > 4500:
            return text

        cache_key = (text.lower(), source, target)
        if cache_key in self._cache:
            return self._cache[cache_key]

        self.last_error = None
        errors: list[str] = []

        if source.startswith("en") and target.startswith("ru"):
            result = self._en_to_ru(text, errors)
        elif source.startswith("ru") and target.startswith("en"):
            result = self._ru_to_en(text, errors)
        else:
            result = self._google(text, source, target, errors) or text

        if errors and result == text:
            self.last_error = "; ".join(errors[:2])

        self._cache[cache_key] = result
        if len(self._cache) > 400:
            self._cache = dict(list(self._cache.items())[-200:])
        return result

    def _en_to_ru(self, text: str, errors: list[str]) -> str:
        # 1) Lock known Discord phrases as ASCII placeholders
        work, phrases = self._apply_phrases(text, PHRASES_EN_RU)

        # 2) Translate remaining English with Google
        if self._looks_english(work):
            translated = self._google(work, "en", "ru", errors)
            if translated:
                work = translated

        # 3) Restore phrase placeholders
        work = self._restore_placeholders(work, phrases)

        # 4) Fix residual Google mistakes
        work = self._fixup_ru(work)
        return self._naturalize_ru(work)

    def _ru_to_en(self, text: str, errors: list[str]) -> str:
        work, phrases = self._apply_phrases(text, PHRASES_RU_EN)
        if self._looks_russian(work):
            translated = self._google(work, "ru", "en", errors)
            if translated:
                work = translated
        work = self._restore_placeholders(work, phrases)
        return work.strip()

    @staticmethod
    def _apply_phrases(
        text: str, phrases: list[tuple[re.Pattern, str]]
    ) -> tuple[str, dict[str, str]]:
        mapping: dict[str, str] = {}
        out = text
        for i, (pat, replacement) in enumerate(phrases):
            token = f"XXPHRASE{i}XX"

            def repl(_m, _tok=token, _rep=replacement):
                mapping[_tok] = _rep
                return _tok

            out = pat.sub(repl, out)
        return out, mapping

    @staticmethod
    def _restore_placeholders(text: str, mapping: dict[str, str]) -> str:
        out = text
        # Google may add spaces inside token: XX PHRASE 0 XX
        for token, phrase in mapping.items():
            out = out.replace(token, phrase)
            spaced = " ".join(token)
            out = out.replace(spaced, phrase)
            # Case variants
            out = re.sub(re.escape(token), phrase, out, flags=re.I)
        return out

    def _google(self, text: str, source: str, target: str, errors: list[str]) -> str | None:
        # Skip if only placeholders / punctuation left
        stripped = re.sub(r"XXPHRASE\d+XX", "", text).strip(" ,.;:!?\n\t")
        if not stripped:
            return text
        try:
            # Keep chunks under Google limits; prefer clause split
            chunks = self._chunk(text, 420)
            parts: list[str] = []
            for chunk in chunks:
                result = GoogleTranslator(source=source, target=target).translate(chunk)
                if result and result.strip():
                    parts.append(result.strip())
                else:
                    parts.append(chunk)
            return " ".join(parts).strip()
        except Exception as e:
            errors.append(str(e))
            return None

    @staticmethod
    def _fixup_ru(text: str) -> str:
        out = text
        for pat, repl in FIXUPS_RU:
            out = pat.sub(repl, out)
        return out

    @staticmethod
    def _naturalize_ru(text: str) -> str:
        text = re.sub(r"\s{2,}", " ", text).strip()
        # Capitalize after sentence end
        parts = re.split(r"([.!?]\s+)", text)
        out: list[str] = []
        for i, p in enumerate(parts):
            if i % 2 == 0 and p:
                out.append(p[0].upper() + p[1:] if p[0].islower() else p)
            else:
                out.append(p)
        result = "".join(out).strip()
        result = re.sub(r"\bAlso\s+Также\b", "Также", result)
        result = re.sub(r"\bAlso\s+", "Также ", result)
        # "Также Не пингуйте" → "Также не пингуйте"
        result = re.sub(r"\bТакже\s+Не\b", "Также не", result)
        result = re.sub(r",\s*Спасибо\b", ". Спасибо", result)
        result = re.sub(r"\s+,", ",", result)
        result = re.sub(r"\s{2,}", " ", result)
        return result.strip()

    @staticmethod
    def _looks_english(text: str) -> bool:
        letters = re.findall(r"[A-Za-zА-Яа-яЁё]", text)
        if not letters:
            return False
        latin = sum(1 for c in letters if ("A" <= c <= "Z") or ("a" <= c <= "z"))
        return latin / len(letters) > 0.35

    @staticmethod
    def _looks_russian(text: str) -> bool:
        letters = re.findall(r"[A-Za-zА-Яа-яЁё]", text)
        if not letters:
            return False
        cyr = sum(1 for c in letters if ("А" <= c <= "я") or c in "Ёё")
        return cyr / len(letters) > 0.35

    @staticmethod
    def _clean(text: str) -> str:
        text = text.replace("\ufeff", "").replace("\xa0", " ")
        text = re.sub(r"[ \t]+", " ", text)
        return text.strip()

    @staticmethod
    def _chunk(text: str, size: int) -> list[str]:
        if len(text) <= size:
            return [text]
        parts: list[str] = []
        buf = ""
        for word in text.split(" "):
            if len(buf) + len(word) + 1 > size and buf:
                parts.append(buf)
                buf = word
            else:
                buf = f"{buf} {word}".strip()
        if buf:
            parts.append(buf)
        return parts
