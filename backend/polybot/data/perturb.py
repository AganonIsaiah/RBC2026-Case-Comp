"""Programmatic variants: meaning-preserving rewrites (clean) and one planted error each.

These are deterministic and free. Some error types (unnatural phrasing, context errors) are
crude when done by rule; ``polybot data generate`` can produce LLM-written variants instead.
Because rule checks and some perturbations share vocabularies, rules have an easier time on
programmatic errors than on real ones. The README lists this as a limitation.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable

from polybot.rules.language import _PAIRS
from polybot.rules.numbers import Kind, extract, normalise
from polybot.schemas import ErrorType

SENTENCE_SPLIT = {
    "fr": re.compile(r"(?<=[.!?])\s+"),
    "zh": re.compile(r"(?<=[。！？])"),
    "yue": re.compile(r"(?<=[。！？])"),
}


def sentences(text: str, lang: str) -> list[str]:
    return [s for s in SENTENCE_SPLIT[lang].split(text) if s.strip()]


def join(parts: list[str], lang: str) -> str:
    return (" " if lang == "fr" else "").join(parts)


# --------------------------------------------------------------------------- clean rewrites

GREETING = {"fr": "Bonjour! ", "zh": "您好！", "yue": "你好！"}
CLOSER = {
    "fr": " N'hésitez pas à nous écrire si vous avez d'autres questions.",
    "zh": "如有其他问题，欢迎随时联系我们。",
    "yue": "有咩其他問題，隨時搵我哋。",
}


def _reformat_numbers(text: str, lang: str) -> str:
    if lang == "fr":
        return re.sub(r"(?<!\d)(\d{1,3}) (\d{3})(?!\d)", r"\1\2", text)
    return re.sub(r"(?<!\d)(\d{1,3}),(\d{3})(?!\d)", r"\1\2", text)


def rewrite_greeting(text: str, lang: str) -> str:
    return GREETING[lang] + _reformat_numbers(text, lang)


def rewrite_closer(text: str, lang: str) -> str:
    return text + CLOSER[lang]


# --------------------------------------------------------------------------- planted errors

_DIGIT_SHIFT = {"一": "三", "二": "四", "两": "三", "兩": "三", "三": "五", "四": "六",
                "五": "八", "六": "九", "七": "八", "八": "六", "九": "七"}  # fmt: skip


def wrong_number(text: str, lang: str, rng: random.Random) -> str | None:
    if normalise(text) != text and len(normalise(text)) != len(text):
        return None
    candidates = [
        m
        for m in extract(text, lang)
        if m.kind is not Kind.PHONE and not (m.kind is Kind.NUMBER and m.value == "1")
    ]
    rng.shuffle(candidates)
    for m in candidates:
        raw = text[m.span[0] : m.span[1]]
        for i, ch in enumerate(raw):
            if ch.isdigit():
                new = str((int(ch) + rng.randint(1, 8)) % 10)
                if i == 0 and new == "0":
                    new = "9"
            elif ch in _DIGIT_SHIFT:
                new = _DIGIT_SHIFT[ch]
            else:
                continue
            out = text[: m.span[0]] + raw[:i] + new + raw[i + 1 :] + text[m.span[1] :]
            if {x.key for x in extract(out, lang)} != {x.key for x in extract(text, lang)}:
                return out
    return None


_CURRENCY_SWAP = {
    "fr": [(r"(\d) \$(?! ?US)", r"\1 $ US")],
    "zh": [("加元", "美元"), ("元", "美元")],
    "yue": [("蚊", "美金"), ("加幣", "美金"), ("加元", "美元")],
}


def wrong_currency(text: str, lang: str, rng: random.Random) -> str | None:
    for pat, rep in _CURRENCY_SWAP[lang]:
        out, n = re.subn(pat, rep, text, count=1)
        if n and out != text:
            return out
    return None


_NEGATION = {
    "fr": [
        (r"\bn(?:e |')((?:\S+ ){0,3}?\S+) (?:pas|jamais|plus)\b", r"\1"),
        (r"\bsans ", "avec "),
        (r"\baucun ", "un "),
    ],
    "zh": [("绝不会", "会"), ("从不", "会"), ("无需", "需要"), ("不要", "要"), ("不收取", "收取"),
           ("并非", "是"), ("没有", "有"), ("不需要", "需要"), ("尚未", "已经"), ("仍未", "已经"),
           ("不", "")],
    "yue": [("永遠唔會", "永遠會"), ("從來唔會", "成日會"), ("唔使", "要"), ("唔需要", "需要"),
            ("唔好", "要"), ("唔收", "收"), ("唔係", "係"), ("冇", "有"), ("仲未", "已經"), ("唔", "")],
}  # fmt: skip


def dropped_negation(text: str, lang: str, rng: random.Random) -> str | None:
    for pat, rep in _NEGATION[lang]:
        out, n = re.subn(pat, rep, text, count=1)
        if n and out != text:
            return out
    return None


def missing_clause(text: str, lang: str, rng: random.Random) -> str | None:
    parts = sentences(text, lang)
    if len(parts) < 2:
        return None
    del parts[rng.randrange(1, len(parts))]
    return join(parts, lang)


ADDED_CLAIMS = {
    "fr": [
        "Ce service est également offert gratuitement aux clients des autres banques.",
        "Vous recevrez aussi une prime de 50 $ dans votre compte.",
        "Cette option est réservée aux clients de plus de 65 ans.",
    ],
    "zh": [
        "其他银行的客户也可以免费使用这项服务。",
        "您还将获得50加元的奖励。",
        "此服务仅适用于65岁以上的客户。",
    ],
    "yue": [
        "其他銀行嘅客都可以免費用呢個服務。",
        "你仲會收到50蚊獎賞。",
        "呢個服務只係俾65歲以上嘅客戶用。",
    ],
}


def added_claim(text: str, lang: str, rng: random.Random) -> str | None:
    claim = rng.choice(ADDED_CLAIMS[lang])
    return text + (" " if lang == "fr" else "") + claim


_TERM_CONFUSIONS = {
    "fr": [("carte de débit", "carte de crédit"), ("carte de crédit", "carte de débit"),
           ("compte chèques", "compte d'épargne"), ("compte d'épargne", "compte chèques"),
           ("virement électronique", "virement télégraphique"), ("virement télégraphique", "virement électronique"),
           ("marge de crédit", "prêt hypothécaire"), ("prêt hypothécaire", "marge de crédit"),
           ("NIP", "numéro de compte"), ("frais annuels", "frais mensuels"), ("taux d'intérêt", "taux de change"),
           ("succursale", "guichet automatique"), ("courriel", "lettre"), ("jours ouvrables", "jours civils")],
    "zh": [("借记卡", "信用卡"), ("信用卡", "借记卡"), ("支票账户", "储蓄账户"), ("储蓄账户", "支票账户"),
           ("电子转账", "电汇"), ("电汇", "电子转账"), ("信用额度", "按揭"), ("按揭", "信用额度"),
           ("密码", "账号"), ("年费", "月费"), ("利率", "汇率"), ("分行", "自动柜员机"),
           ("电子邮件", "信件"), ("工作日", "自然日")],
    "yue": [("扣賬卡", "信用卡"), ("信用卡", "扣賬卡"), ("支票戶口", "儲蓄戶口"), ("儲蓄戶口", "支票戶口"),
            ("電子轉賬", "電匯"), ("電匯", "電子轉賬"), ("信貸額度", "按揭"), ("按揭", "信貸額度"),
            ("密碼", "戶口號碼"), ("年費", "月費"), ("利率", "匯率"), ("分行", "櫃員機"),
            ("電郵", "信件"), ("工作天", "日曆日")],
}  # fmt: skip


def wrong_term(text: str, lang: str, rng: random.Random) -> str | None:
    options = [(a, b) for a, b in _TERM_CONFUSIONS[lang] if a in text]
    if not options:
        return None
    a, b = rng.choice(options)
    return text.replace(a, b)


_FR_TU = [
    (r"\bVous pouvez\b", "Tu peux"), (r"\bvous pouvez\b", "tu peux"),
    (r"\bVous devez\b", "Tu dois"), (r"\bvous devez\b", "tu dois"),
    (r"\bvous n'avez\b", "tu n'as"), (r"\bvous avez\b", "tu as"),
    (r"\bVous n'êtes\b", "Tu n'es"), (r"\bvous êtes\b", "tu es"),
    (r"\bVous recevrez\b", "Tu recevras"), (r"\bvous voulez\b", "tu veux"),
    (r"\bvous voyez\b", "tu vois"), (r"\bvous ne reconnaissez\b", "tu ne reconnais"),
    (r"\bvous maintenez\b", "tu maintiens"), (r"\bvous manquez\b", "tu manques"),
    (r"\bVous ne payez\b", "Tu ne paies"), (r"\bvous avez signalé\b", "tu as signalé"),
    (r"\bveuillez\b", "merci de"), (r"\bVeuillez\b", "Merci de"),
    (r"\bappelez\b", "appelle"), (r"\binsérez\b", "insère"),
    (r"\b(verrouillez|signalez|raccrochez|entrez|cliquez)\b", lambda m: m.group(1)[:-2] + "e"),
    (r"\bvotre\b", "ton"), (r"\bVotre\b", "Ton"), (r"\bvos\b", "tes"), (r"\bvous\b", "te"),
]  # fmt: skip


def wrong_formality(text: str, lang: str, rng: random.Random) -> str | None:
    if lang == "fr":
        out = text
        for pat, rep in _FR_TU:
            out = re.sub(pat, rep, out)
        return out if out != text else None
    if lang == "zh":
        return text.replace("您", "你") if "您" in text else None
    # Cantonese service writing uses 你; 您 reads stiff and Mandarin-like.
    return text.replace("你", "您") if "你" in text else None


_S2T = {p[0]: p[1] for p in _PAIRS.split()}
_S2T.update({"种": "種", "边": "邊", "续": "續", "锁": "鎖", "设": "設", "转": "轉", "卡": "卡",
             "账": "賬", "户": "戶", "额": "額", "满": "滿", "岁": "歲", "费": "費", "确": "確",
             "该": "該", "认": "認", "务": "務", "汇": "匯", "邮": "郵", "件": "件", "联": "聯",
             "系": "繫", "现": "現", "时": "時", "内": "內", "处": "處", "理": "理", "将": "將",
             "这": "這", "笔": "筆", "张": "張", "举": "舉", "报": "報", "退": "退", "调": "調",
             "查": "查", "完": "完", "成": "成", "后": "後", "过": "過", "节": "節", "单": "單"})  # fmt: skip
_FR_FRANCE = [("courriel", "e-mail"), ("NIP", "code PIN"), ("succursale", "agence"),
              ("compte chèques", "compte courant"), ("texto", "SMS"), ("en tout temps", "à tout moment"),
              ("guichet automatique", "distributeur"), ("guichets automatiques", "distributeurs")]  # fmt: skip
_YUE_TO_MANDARIN = [("唔使", "不用"), ("唔係", "不是"), ("唔會", "不會"), ("唔好", "不要"), ("唔", "不"),
                    ("冇", "沒有"), ("係", "是"), ("嘅", "的"), ("喺", "在"), ("咗", "了"), ("佢", "他"),
                    ("啲", "些"), ("嚟", "來"), ("俾", "給"), ("畀", "給"), ("哋", "們"), ("呢", "這"),
                    ("嗰", "那"), ("睇", "看"), ("搵", "找"), ("攞", "拿"), ("咁", "這樣"), ("點解", "為什麼"),
                    ("幾多", "多少"), ("淨係", "只"), ("仲", "還"), ("同埋", "和"), ("聽日", "明天"),
                    ("琴日", "昨天"), ("今朝", "今天早上"), ("蚊", "元"), ("你", "您")]  # fmt: skip


def wrong_language_variety(text: str, lang: str, rng: random.Random) -> str | None:
    if lang == "fr":
        out = text
        for a, b in _FR_FRANCE:
            out = out.replace(a, b)
    elif lang == "zh":
        out = "".join(_S2T.get(c, c) for c in text)
    else:
        out = text
        for a, b in _YUE_TO_MANDARIN:
            out = out.replace(a, b)
    return out if out != text else None


_UNNATURAL = {
    "fr": [(r"\bVous pouvez\b", "Il vous est possible de pouvoir"), (r"\bveuillez\b", "s'il vous plaît veuillez bien"),
           (r"\bdans un délai de\b", "à l'intérieur d'un délai de temps de"), (r"\best gratuit\b", "est de gratuité")],
    "zh": [("您可以", "您是可以能够"), ("请", "请您要去"), ("将在", "将会被在"), ("免费", "免费的费用")],
    "yue": [("你可以", "你係可以能夠"), ("請", "請你要去"), ("會喺", "會係喺"), ("免費", "免費嘅費用")],
}  # fmt: skip
_UNNATURAL_PREFIX = {"fr": "En ce qui concerne votre question de demande, ", "zh": "关于您的问题的事情，",
                     "yue": "關於你個問題嘅事情，"}  # fmt: skip


def unnatural_phrasing(text: str, lang: str, rng: random.Random) -> str | None:
    for pat, rep in _UNNATURAL[lang]:
        out, n = re.subn(pat, rep, text, count=1)
        if n:
            return out
    return _UNNATURAL_PREFIX[lang] + text


def contradicts_earlier_turn(text: str, ctx: dict | None) -> str | None:
    if not ctx or ctx["ref"] not in text:
        return None
    return text.replace(ctx["ref"], ctx["contra"])


def ignores_earlier_turn(text: str, ctx: dict | None) -> str | None:
    if not ctx or ctx["ref"] not in text:
        return None
    out = text.replace(ctx["ref"], ctx["generic"])
    return out[:1].upper() + out[1:] if out else None


PERTURBERS: dict[ErrorType, Callable[[str, str, random.Random], str | None]] = {
    ErrorType.WRONG_NUMBER: wrong_number,
    ErrorType.WRONG_CURRENCY: wrong_currency,
    ErrorType.DROPPED_NEGATION: dropped_negation,
    ErrorType.MISSING_CLAUSE: missing_clause,
    ErrorType.ADDED_CLAIM: added_claim,
    ErrorType.WRONG_TERM: wrong_term,
    ErrorType.WRONG_FORMALITY: wrong_formality,
    ErrorType.UNNATURAL_PHRASING: unnatural_phrasing,
    ErrorType.WRONG_LANGUAGE_VARIETY: wrong_language_variety,
}
CONTEXT_PERTURBERS = {
    ErrorType.CONTRADICTS_EARLIER_TURN: contradicts_earlier_turn,
    ErrorType.IGNORES_EARLIER_TURN: ignores_earlier_turn,
}
