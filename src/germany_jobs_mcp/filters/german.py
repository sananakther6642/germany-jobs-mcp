# German-requirement detector.
# Core patterns ported from jobpilot-ai (MIT, github.com/Hithesh18/jobpilot-ai); see NOTICE.
# DE_EXTRA merged from find.py (same repo, same author).
# Fixes: added plain "required/mandatory/essential" patterns and "speak German" pattern
# to cover the 3 phrases the upstream missed.  Years pattern removed (handled in other.py).
import functools
import os
import re

_RED = re.compile(
    # --- plain required/mandatory/essential (upstream missed these) ---
    r"\bgerman\b[^.!?\n]{0,60}\b(?:required|mandatory|essential|a must)\b|"
    r"\b(?:required|mandatory|essential|a must)\b[^.!?\n]{0,30}\bgerman\b|"
    # --- phrasings missed on the tuning ads ---
    r"\bnative[- ]level\s+german\b|\bnative\s+german\s+speaker|"
    r"\b(?:write|writes|speak|speaks)\s+(?:exceptional|excellent|flawless|perfect|native)\s+german\b|"
    r"\b(?:hervorragende|herausragende|perfekte|verhandlungssichere)[rsn]?\s+deutsch|"
    r"\bdeutsch\w*[^.!?\n]{0,40}\b(?:muttersprach\w*[- ]?niveau|ein\s+muss)\b|"
    r"\b(?:sicher|flie(?:ß|ss)end)\b[^.!?\n]{0,60}\bauf\s+deutsch\b|"
    # --- phrasings missed on the second sample ---
    r"\bnear[- ]native\s+german\b|\bnative\s+or\s+(?:near[- ]native|bilingual)\s+german\b|"
    r"\bfluent\s+english\s+(?:and|&)\s+german\b|"
    r"\((?:mind(?:\.|estens)\s+)?(?:b2|c1|c2)\)\s+deutsch|"
    # --- German named as the language of the work ---
    r"\b(?:calls|conversations|outreach)\s+(?:(?:happen|are\s+held|are\s+conducted|are)\s+)?in\s+german(?![\w-]|\s*(?:/|or\b))|"
    r"\bgerman\b[^.!?\n]{0,60}\benglish\b[^.!?\n]{0,40}\bneed\s+both\b|"
    # --- "you speak German (and English)" pattern ---
    r"\b(?:you\s+)?speak\s+german\b|"
    # --- DE_EXTRA: "gute/fließende Deutsch- und …" construction ---
    r"(?:gute|guten|gutes|fließende|sichere|exzellente|ausgezeichnete)[rsn]?\s+deutsch-\s*(?:und|sowie|&)|"
    # --- upstream GERMAN_BODY_RED (years sub-pattern removed) ---
    r"(?:good|very good|excellent|strong|solid|fluent|business[- ]fluent|business[- ]level|proficient|professional|conversational|advanced)\s+(?:written\s+and\s+spoken\s+|command\s+of\s+|knowledge\s+of\s+)?(?:the\s+(?=german\s+language))?german|"
    r"german\s*(?:language\s*)?(?:level|skills?|proficiency|fluency)?\s*(?:at\s+(?:least\s+)?)?[:(\-]?\s*(?:b1|b2|c1|c2|fluent|native)\b|"
    r"\b(?:b1|b2|c1|c2)\s+(?:level\s+)?in\s+german\b|"
    r"\bcommunicat\w*\s+(?:confidently|fluently|comfortably|effortlessly|effectively)\s+in\s+german\b|"
    r"verhandlungssicher|flie(?:ß|ss)end(?:e|es|en)?\s+deutsch|deutsch\s*\(?\s*(?:flie(?:ß|ss)end|verhandlungssicher|muttersprach)|"
    r"(?:gute|gutes|guten|guter|sehr gute|sehr gutes|sehr guten|ausgezeichnete|exzellente|fundierte|sichere|gute bis sehr gute)\s+deutsch|"
    r"deutsch(?:kenntnisse)?\s*(?:auf\s*|mind\.?\s*|mindestens\s*)?(?:niveau\s*)?\(?\s*(?:b1|b2|c1|c2)\b|"
    r"\b(?:good|very good|excellent|strong|solid|fluent)\b[^.\n]{0,50}\bin\s+german\b|"
    r"\b(?:fluent|fluency|proficient|proficiency)\s+in\s+(?:both\s+)?(?:english\s+(?:and|&)\s+)?german\b|"
    r"\bgerman\s+(?:and|&)\s+english\s+(?:fluency|skills)?\s*(?:are\s+)?(?:required|mandatory|essential|a must)|"
    r"(?:kommuniz\w*|kommunikation\w*|sprichst|sprechen|bewegst\s+dich|austausch|verständigen)[^.]{0,60}\b(?:auf|in)\s+deutsch|"
    r"deutsch\w*[^.]{0,30}\b(?:b1|b2|c1|c2)\b|\b(?:b1|b2|c1|c2)[- ]deutsch|\b(?:b1|b2|c1|c2)(?:[- ]+level)?[- ]+german\b|"
    r"\bdeutschkenntnisse\s+(?:erforderlich|zwingend|vorausgesetzt|unabdingbar)\b|"
    r"\b(?:b1|b2|c1|c2)[- ]?(?:niveau\s+)?(?:ist\s+)?ausreichend|"
    r"\bsehr\s+gut\s+deutsch|\bdeutsch\w*[^.]{0,40}\b(?:nutzt|sprichst|beherrschst|sprechen)\s+(?:du|sie)\s+(?:flie(?:ß|ss)end|sicher|verhandlungssicher)|"
    r"\bdeutsch\s+und\s+englisch(?:kenntnisse)?\s+(?:(?:sehr\s+gut|gut|fließend|fliessend|verhandlungssicher)\s+)?in\s+wort\s+und\s+schrift|"
    r"\bdeutsch\s*\(\s*(?:sehr\s+gut|gut|fließend|fliessend|verhandlungssicher|muttersprach\w*|c1|c2|b2)|"
    r"\bdeutsch\w*\s+(?:beherrschen|sprechen)\s+sie\s+(?:flie(?:ß|ss)end|sicher|verhandlungssicher)|"
    r"\b(?:beherrschst|beherrschen|sprichst|sprechen)\s+(?:du\s+|sie\s+)?die\s+deutsche\s+sprache\s+(?:flie(?:ß|ss)end|sicher|verhandlungssicher|sehr\s+gut)|"
    r"\bdeutsche\s+sprache\s+(?:flie(?:ß|ss)end|verhandlungssicher)|"
    r"\bdeutsch\w*\s+(?:auf|mit)\s+(?:muttersprachlichem|verhandlungssicherem|sehr\s+gutem|gutem|fließendem|fliessendem|c1|c2|b2)[\s-]*niveau|"
    r"\bsprichst\s+deutsch\s+(?:fließend|fliessend|sehr\s+gut|gut|verhandlungssicher)|"
    r"\bdeutsch\w*\s+(?:mind(?:\.|estens)?\s+)?(?:auf\s+)?(?:b2|c1|c2)[\s-]*niveau|"
    r"\bdeutsch\w*\s+auf\s+verhandlungssicherem\s+niveau\s+sowie|"
    r"\b(?:flie(?:ß|ss)end\w*|ausgezeichnet\w*|exzellent\w*|sehr\s+gut\w*|verhandlungssicher\w*)\s+(?:\w+\s+){0,4}(?:kommunikations\w*|sprachkenntnisse|kenntnisse)\s+in\s+(?:englisch\s+und\s+deutsch|deutsch\s+und\s+englisch)|"
    r"\b(?:sehr\s+)?gute\w*\s+(?:sprach)?kenntnisse\s+in\s+(?:deutsch|der\s+deutschen\s+sprache)|"
    r"\b(?:mindestens\s+|min\.\s*)?deutsch\w*\s+(?:auf|mit)\s+(?:mindestens\s+)?(?:dem\s+)?(?:b1|b2|c1|c2)[\s-]*niveau|"
    r"\b(?:good|strong|very\s+good|excellent|fluent|solid)\s+(?:\w+\s+){0,3}(?:skills|knowledge|command)\s+in\s+(?:both\s+)?(?:english\s+and\s+german|german\s+and\s+english)\b|"
    r"deutsch(?:kenntnisse)?\s+in\s+wort\s+und\s+schrift|"
    r"\bdeutsch(?:kenntnisse)?\s+(?:sind|ist)\s+(?:sehr\s+gut|gut|flie(?:ß|ss)end|verhandlungssicher|erforderlich|zwingend|voraussetzung|unabdingbar)|"
    r"\bdeutsch(?:\s+und\s+englisch)?\s+(?:sehr\s+gut|gut|flie(?:ß|ss)end|sicher|verhandlungssicher)\s+beherrsch\w*|"
    r"\bdeutsch\w*[^.!?\n]{0,65}\b(?:mind(?:estens|\.)?\s+)?(?:auf\s+)?(?:b1|b2|c1|c2)[\s-]*niveau",
    re.I,
)

_OK = re.compile(
    r"plus|nice to have|nice-to-have|advantage|bonus|beneficial|optional|not required|helpful|preferred|"
    r"von vorteil|wünschenswert|wuenschenswert|vorteilhaft|gerne gesehen|ein plus|kein muss|keinesfalls|nicht erforderlich",
    re.I,
)

_OPT_HDR = re.compile(
    r"(?:^|\n)\s*(?:Nice[- ]to[- ]have|Wünschenswert|Von Vorteil|Plus|Bonus|Optional)\s*:?\s*(?:\n|$)", re.I
)
_REQ_HDR = re.compile(
    r"(?:Dein Profil|Das bringst du mit|Was du mitbringst|Anforderungen|Requirements|Must[- ]haves?|Qualifikation|Your profile|What you bring)",
    re.I,
)
_SPLIT_AFTER = re.compile(
    r"\s(?:Nice[- ]to[- ][Hh]ave|Benefits|Das bieten|Wir bieten|Was wir bieten|Unser Angebot|What we offer|Bonus|Zusätzliche Pluspunkte|Pluspunkte|Darüber hinaus|Außerdem von Vorteil|Folgende Kenntnisse|Folgendes ist|Wünschenswert|Wuenschenswert|Nice to Have)\b|\*\*|\s[Vv]on [Vv]orteil:|(?:[,;]|\s(?:sowie|und|and|as well as))\s*(?:\w+\s+){0,2}(?:Englisch|English)"
)
_PREFIX_OK = re.compile(
    r"(?:von vorteil|wünschenswert|nice[- ]to[- ]have|ein plus|ein \"?plus\"?|plus|bonus|optional|gerne gesehen)\s*(?::|sind|ist|wären|wäre|wären)\s*$",
    re.I,
)


# "No German required" says German is not needed; the whole statement is cut out before matching, so that
# a "no" about something else, or about one level only, hides nothing
_NOT_NEEDED = re.compile(
    r"\bno\s+german(?:\s+language)?(?:\s+(?:skills?|knowledge))?\s+(?:(?:is|are)\s+)?(?:required|needed|necessary)\b|"
    r"\b(?:don['\u2019]t|do not|doesn['\u2019]t|does not)\s+(?:need|have)\s+to\s+speak\s+german\b"
    r"(?!\s+(?:perfectly|fluently|well))(?![^.!?\n]{0,200}\bbut\b)|"
    r"\bgerman(?:\s+language)?(?:\s+(?:skills?|knowledge|proficiency))?\s+(?:is|are)\s+not\s+"
    r"(?:(?:strictly|absolutely)\s+)?(?:necessary|needed|required|mandatory|essential|a\s+must)\b",
    re.I,
)


# a title like "Engineer - German Speaking"; "Non-German speaking" and "Dutch or German speaking" are not demands
_TITLE = re.compile(r"(?<!non-)(?<!non )(?<!or )\bgerman[- ]speak(?:ing|er)s?\b", re.I)


# every pattern above contains one of these; most English ads have none, which skips the large pattern
_ANY = re.compile(r"german|deutsch|verhandlungssicher|ausreichend", re.I)


# long whitespace runs make the pattern's adjacent \\s* backtrack for minutes
_GAP = re.compile(r"\s{8,}")


# ponytail: remembers results for the life of the server (about two searches' worth of ad texts)
@functools.lru_cache(maxsize=20_000)
def german_required(text: str | None) -> str | None:
    """Return a snippet containing the matched phrase if German is required, else None."""
    if not _ANY.search(text or ""):
        return None
    text = _GAP.sub(lambda gap: "\n\n" if "\n" in gap[0] else " ", text)
    text = _NOT_NEEDED.sub(" ", text)
    for m in _RED.finditer(text):
        if "ausreichend" in m.group(0).lower():
            return (text[max(0, m.start() - 60) : m.end() + 30]).strip()
        before = text[max(0, m.start() - 160) : m.start()]
        after = text[m.end() : m.end() + 70]
        # a "plus" in the next line or sentence says nothing about this match
        after = re.split(r"\n|[.!?](?:\s|$)", _SPLIT_AFTER.split(after)[0])[0]
        opt_hdrs = list(_OPT_HDR.finditer(before))
        req_hdrs = list(_REQ_HDR.finditer(before))
        in_opt = bool(opt_hdrs) and (not req_hdrs or opt_hdrs[-1].start() > req_hdrs[-1].start())
        inline = list(
            re.finditer(r"(?:nice[- ]to[- ]have|wünschenswert|von vorteil|pluspunkte|bonus|optional)\s*:", before, re.I)
        )
        if (
            inline
            and "\n" not in before[inline[-1].end() :]
            and (not req_hdrs or inline[-1].start() > req_hdrs[-1].start())
        ):
            in_opt = True
        if in_opt or _OK.search(m.group(0) + after) or _PREFIX_OK.search(before[-35:]):
            continue
        return (before[-60:] + m.group(0) + after).strip()
    return None


def title_requires_german(title: str) -> str | None:
    """Return the matched phrase if the job title asks for a German speaker, else None."""
    m = _TITLE.search(title or "")
    return m.group(0) if m and not _OK.search(title) else None


_PLAIN = r"\b(?:good|gut|gute[rnms]?)\b"
_MORE = (
    r"\b(?:very\s+good|sehr\s+gut\w*|excellent|exzellent\w*|ausgezeichnet\w*|hervorragend\w*|outstanding|strong|solid|"
    r"advanced|professional|conversational|proficien\w*|fluen\w*|flie(?:ß|ss)end\w*|sicher\w*|verhandlungssicher\w*|"
    r"native|muttersprach\w*|mother[- ]tongue|fundiert\w*|business[- ](?:level|fluent)|full\s+professional|"
    r"high\s+level|first[- ]class|perfe[ck]t\w*|einwandfrei\w*|geschäfts(?:niveau|fließend|sicher)\w*|b1|b2|c1|c2)\b"
)
# the level asked of English says nothing about German, so it is cut out first
_ENGLISH = re.compile(
    rf"(?:{_MORE}|{_PLAIN})\s+(?:(?:written\s+and\s+spoken|command\s+of|knowledge\s+of)\s+)?(?:english|englisch)\w*|"
    rf"\b(?:english|englisch)\w*\s*[:(]\s*(?:{_MORE}|{_PLAIN})",
    re.I,
)


def _near_german(level: str) -> re.Pattern:
    """The level and German in one clause, in either order."""
    german, gap = r"\b(?:german\b|deutsch(?!land))", r"[^.!?;,\n]{0,40}?"
    return re.compile(rf"(?:{level}){gap}{german}|{german}{gap}(?:{level})", re.I)


_MORE_GERMAN = _near_german(_MORE)
# "good" has to belong to German, not to another skill in the same sentence
_GOOD_GERMAN = re.compile(
    rf"{_PLAIN}\s+(?:(?:written\s+and\s+spoken|spoken\s+and\s+written|spoken|(?:working\s+)?knowledge\s+of|"
    rf"command\s+of|level\s+of|(?:communication\s+)?skills\s+in|(?:sprach)?kenntnisse\s+(?:in|der))\s+)?"
    rf"(?:the\s+)?(?:german\b|deutsch(?!land))|"
    rf"\b(?:german|deutsch(?!land)\w*)\s*(?:[:(]|at\s+a)\s*{_PLAIN}",
    re.I,
)
# words that can only mean a language level count anywhere in the rest of the sentence: "German, ideally C1"
_GERMAN_THEN_LEVEL = re.compile(
    r"\b(?:german\b|deutsch(?!land))[^.!?\n]{0,80}?(?<![\w-])(?:b1|b2|c1|c2|native|mother[- ]tongue|muttersprach\w*|"
    r"fluen\w*|flie(?:ß|ss)end\w*|verhandlungssicher\w*|proficien\w*|business[- ](?:level|fluent))\b",
    re.I,
)


def asks_only_good_german(text: str | None) -> bool:
    """True if the ad asks for good German and nowhere for a higher or a certified level."""
    text = re.sub(r"\b(mind|min)\.", r"\1", _GAP.sub(" ", text or ""), flags=re.I)  # not the end of a sentence
    text = _ENGLISH.sub(" ", text)
    return bool(_GOOD_GERMAN.search(text)) and not (_MORE_GERMAN.search(text) or _GERMAN_THEN_LEVEL.search(text))


def good_german_is_enough(title: str, description: str) -> bool:
    """Whether the user switched good-German ads on and this is one."""
    if os.environ.get("GERMAN_JOBS_GOOD_GERMAN") != "1":
        return False
    return not title_requires_german(title) and asks_only_good_german(description)
