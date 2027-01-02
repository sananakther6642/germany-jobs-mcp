"""Ad-language, years, seniority, entry-level, and permit-phrase filters."""

import re

from germany_jobs_mcp.dedupe import one_spelling

# English and German function words used for language detection
_EN_WORDS = re.compile(
    r"\b(?:the|and|of|to|in|is|for|with|you|your|we|our|will|are|this|that|have|from|be|as|an|at|on|by|or|it|not|they|their|can|work|team|join|looking|experience|skills|role|position)\b",
    re.I,
)
_DE_WORDS = re.compile(
    r"\b(?:die|der|das|und|in|zu|mit|für|sie|wir|ihr|ist|sind|wird|werden|haben|einen|eine|einem|einer|des|den|dem|auch|auf|bei|von|an|oder|als|aber|nicht|sich|nach|aus|im|am|zum|zur|über|uns|dein|ihre|mehr|sowie|wir|suchen|bieten|team|stelle|aufgaben|kenntnisse)\b",
    re.I,
)

# decimals are read down: "3.5 years" is 3, and "1.5 years" is not 5
_YEARS = re.compile(
    r"(?<!\d[.,])\b(\d{1,2})(?:[.,]\d)?\s*(?:\+|(?:-|–|to|bis)\s*(\d{1,2})(?:[.,]\d)?)?\s*(?:years?|yrs?|jahre?n?)\b",
    re.I,
)
_YEARS_MIN = re.compile(r"\b(?:at\s+least|minimum|min\.?|mindestens)\s+([2-9]|1\d)\s*(?:years?|yrs?|jahre?n?)\b", re.I)

# "for over 5 years" is a company's history only when the company is the subject: "we have been ... for over"
_BEFORE_NOT_EXPERIENCE = re.compile(
    r"(?:\b(?:we(?:['\u2019]ve| have)(?: been)?|wir|(?:our|the) company has(?: been)?)\b[^.!?\n]{0,50}"
    r"\b(?:for (?:over|more than|nearly|almost)|since|seit(?: über| mehr als)?)|"
    r"\b(?:founded|limited (?:to|for)|(?:period|duration|term) of|(?:next|last|past|coming)|befristet (?:auf|für)))\s+$",
    re.I,
)
# "Jahren" is also "seit 10 Jahren" and "vor 5 Jahren", so it counts only after one of these words
_ASKS_JAHREN = re.compile(r"(?<!seit )\b(?:mit|mindestens|mind\.?|min\.?)\s+$", re.I)

_SENIOR = re.compile(
    # "Halbleiter" is a semiconductor and "Begleiter" a companion
    r"\b(?:senior|\bsr\b|lead(?:er)?|(?!\w*(?:halb|wellen|supra|beg)leiter)\w*leiter(?:in)?|principal|(?<!technical )staff|head\s+of|architect|expert|manager|director|vice\s+president|vp|chief\s+(?:[\w&-]+\s+){0,3}officer|\w*professor(?:in)?)\b",
    re.I,
)

# "Engineer II" and up is a step above entry level, without being senior
_HIGHER_LEVEL = re.compile(r"\b(?:engineer|developer|scientist|analyst|consultant)\s+(?:ii|iii|iv)\b", re.I)

_INTERN = re.compile(
    r"\b(?:intern(?:ship)?s?|working[\s-]students?|student(?:ische\w*|\s+(?:helper|assistant|job|worker))|"
    r"werkstud(?:ent|ier)\w*|(?:bachelor|master)?thesis|(?:abschluss|bachelor|master|diplom)arbeit|"
    r"(?:pflicht)?praktik\w*|ausbildung|duales\s+studium)\b",
    re.I,
)

_PERMIT = re.compile(
    r"\b(?:valid|unrestricted|current|gültige?|unbeschränkte?)\s+(?:eu\s+)?(?:work\s+permit|arbeitserlaubnis|arbeitsrecht|visa|work\s+authorization)\b|"
    r"\bwork\s+permit\s+(?:required|necessary|needed|vorausgesetzt|erforderlich)\b",
    re.I,
)


# ponytail: deny-list, so an unlisted foreign town is kept; the location is shown on every result
_FOREIGN = re.compile(
    r"\b(?:netherlands|nederland|france|switzerland|schweiz|austria|österreich|belgium|spain|italy|poland|denmark|sweden|"
    r"united kingdom|uk|england|ireland|portugal|czechia|luxembourg|usa|united states|india|"
    r"amsterdam|rotterdam|utrecht|eindhoven|delft|den haag|paris|london|hatfield|vienna|wien|zurich|zürich|geneva|basel|"
    r"brugg|madrid|barcelona|milan|warsaw|copenhagen|stockholm|brussels|dublin|lisbon|prague|"
    r"japan|china|philippines|finland|norway|hungary|romania|canada|singapore|tokyo|tokio|manila|linköping|detroit)\b|"
    # "US" and a country prefix as in "CH-Zug", in capitals only
    r"(?-i:\bUS\b|\b(?:US|UK|CH|AT|FR|NL|PL|ES|IT|JP|CN)-(?=[A-ZÄÖÜ]))",
    re.I,
)


_CHOICES = re.compile(r"\s+(?:or|oder)\s+|\s*[/;|]\s*")


_GERMAN_PLACE = re.compile(
    r"(?<![\w-])(?:germany|deutschland|dach|berlin|hamburg|munich|münchen|muenchen|cologne|köln|koeln|frankfurt|stuttgart|"
    r"düsseldorf|dusseldorf|duesseldorf|leipzig|dortmund|essen|bremen|dresden|hannover|hanover|nuremberg|nürnberg|duisburg|"
    r"bochum|wuppertal|bielefeld|bonn|münster|karlsruhe|mannheim|augsburg|wiesbaden|aachen|braunschweig|kiel|chemnitz|"
    r"magdeburg|freiburg|lübeck|erfurt|mainz|rostock|kassel|potsdam|saarbrücken|oldenburg|osnabrück|heidelberg|darmstadt|"
    r"regensburg|ingolstadt|würzburg|wolfsburg|göttingen|ulm|heilbronn|jena|konstanz|paderborn|erlangen|fürth|walldorf|"
    r"garching|montabaur|zweibrücken|ottobrunn|taufkirchen|unterföhring|gilching|oberpfaffenhofen|böblingen|sindelfingen|reutlingen|tübingen|"
    r"bavaria|bayern|baden-württemberg|hessen|hesse|niedersachsen|lower saxony|nordrhein-westfalen|north rhine-westphalia|"
    r"rhineland-palatinate|rheinland-pfalz|saxony|sachsen|thuringia|thüringen|brandenburg|schleswig-holstein|saarland|"
    r"mecklenburg-vorpommern)(?![\w])",
    re.I,
)


def without_country(wanted: str) -> str:
    """ "Berlin, Germany" is asked for as Berlin, which is all many ads say."""
    return re.sub(r"\s*,\s*(?:germany|deutschland|de)$", "", (wanted or "").strip(), flags=re.I)


def in_location(location: str, wanted: str, *, strict: bool = False) -> bool:
    """For "Germany", drop places abroad; otherwise match the wanted place as a word.

    strict is for international employers: a stated location must name a German place. Empty stays unknown.
    """
    wanted = without_country(wanted)
    if not wanted:
        return True
    if wanted.lower() in ("germany", "deutschland"):
        if strict and (location or "").strip():
            # "DE" only counts in capitals and after a comma, as in "Berlin, DE"
            return bool(_GERMAN_PLACE.search(location) or re.search(r",\s*DE\b", location))
        # "Munich or London" is open in Germany; "Frankfurt am Main, Netherlands" is one place abroad
        places = _CHOICES.split(location or "")
        return not _FOREIGN.search(location or "") or any(
            _GERMAN_PLACE.search(place) and not _FOREIGN.search(place) for place in places
        )
    return bool(re.search(rf"(?<!\w){re.escape(one_spelling(wanted))}(?!\w)", one_spelling(location or "")))


def ad_language(text: str) -> str:
    """Classify ad text as 'en', 'de', or 'unknown'."""
    if not text or len(text.split()) < 10:
        return "unknown"
    en = len(_EN_WORDS.findall(text))
    de = len(_DE_WORDS.findall(text))
    total = en + de
    if total < 5:
        return "unknown"
    if en / total >= 0.65:
        return "en"
    if de / total >= 0.65:
        return "de"
    return "unknown"


def years_asked(text: str) -> int | None:
    """Return the smallest years number asked in the text if any bound >= 3, or None.

    For a range like "2-3 years", returns 2 (the lower bound). For a bare "2 years", returns None.
    """
    text = text or ""
    best = None
    for m in _YEARS.finditer(text):
        lo = int(m.group(1))
        hi = int(m.group(2)) if m.group(2) else lo
        if hi >= 3 and not _not_experience(text, m, lo) and (best is None or lo < best):
            best = lo
    for m in _YEARS_MIN.finditer(text):
        n = int(m.group(1))
        if n >= 3 and not _not_experience(text, m, n) and (best is None or n < best):
            best = n
    return best


def _asks_jahren(matched: str, before: str) -> bool:
    # the "mindestens" may be in the match itself
    word = re.match(r"\D*", matched)[0]
    return bool(_ASKS_JAHREN.search(before + word))


def _not_experience(text: str, match: re.Match, years: int) -> bool:
    """An age, a company's history or a contract length, not experience asked of the applicant."""
    before = text[max(0, match.start() - 90) : match.start()]
    # ponytail: above 15 it is never an ask; a company claim of fewer years with no cue word still counts
    return (
        years > 15
        or bool(re.match(r"\s*(?:old|alt|of age|ago)\b", text[match.end() : match.end() + 12], re.I))
        or bool(_BEFORE_NOT_EXPERIENCE.search(before))
        or (match[0].lower().endswith("jahren") and not _asks_jahren(match[0], before))
    )


def is_senior(title: str) -> bool:
    """Return True if the job title indicates a senior/lead/principal level."""
    return bool(_SENIOR.search(title or ""))


def is_entry_level_blocked(title: str, description: str) -> bool:
    """Return True if the ad should be dropped for entry-level filtering.

    Drops: senior titles, level II and up, internships, working-student, thesis posts, and ads asking 3+ years.
    Does NOT drop junior titles (they are entry-level).
    """
    if is_senior(title) or _HIGHER_LEVEL.search(title or "") or _INTERN.search(title or ""):
        return True
    if years_asked(description or "") is not None:
        return True
    return False


def permit_phrase(text: str) -> str | None:
    """Return the matched permit-phrase if found, else None. Flag only, never drops."""
    m = _PERMIT.search(text or "")
    return m.group(0) if m else None


# a yearly amount: 55,000 / 55.000 / 55 000 / 55000 / 55k
_AMOUNT = r"(?<![\d.,])(?:\d{2,3}(?:[.,\u00a0 ]\d{3}|000)|\d{2,3}(?: ?[kK](?![A-Za-z]))?)(?![\d]|[.,]\d)"
_EUR = r"(?:€|EUR(?![A-Za-z])|Euro(?![A-Za-z]))"
_PAY = re.compile(
    rf"(?:{_EUR} ?)?{_AMOUNT}(?: ?{_EUR})?"
    rf"(?: ?(?:-|–|—|to|bis|and|und) ?(?:{_EUR} ?)?{_AMOUNT})?(?: ?{_EUR})?"
)
# only believed next to words about pay, so that budgets and funding are not read as salaries
_PAY_CONTEXT = re.compile(r"salary|compensation|remuneration|gehalt|vergütung|\bwe pay\b|\bbrutto\b|\bOTE\b", re.I)


def salary(text: str) -> str | None:
    """Pay in euros as written in the ad, or None. Monthly and hourly pay say so; yearly pay is preferred."""
    text = re.sub(r"[\u00a0\u202f]", " ", text or "")
    return _yearly(text) or _periodic(text)


def _yearly(text: str) -> str | None:
    for match in _PAY.finditer(text):
        found = match.group().strip()
        if not re.search(_EUR, found):
            continue
        if re.match(r" ?(?:in |of )?(?:equity|stock|shares)", text[match.end() : match.end() + 20], re.I):
            continue
        # "60-70k": the k covers both ends
        thousands = re.search(r"\d ?[kK]", found) is not None
        amounts = [int(re.sub(r"\D", "", a)) for a in re.findall(r"\d{2,3}(?:[.,\u00a0 ]\d{3}|\d{3})?", found)]
        amounts = [a * 1000 if thousands and a < 1000 else a for a in amounts]
        if not amounts or not all(20_000 <= a <= 300_000 for a in amounts):
            continue
        if _PAY_CONTEXT.search(text[max(0, match.start() - 80) : match.end() + 40]):
            return found
    return None


_SMALL = r"(?<![\d.,])(?:\d{1,2}[.,]\d{3}|\d{2,5})(?:[.,]\d{2})?(?![\d]|[.,]\d)"
_SHORT_PAY = re.compile(
    rf"(?:{_EUR} ?)?{_SMALL}(?: ?{_EUR})?(?: ?(?:-|–|—|to|bis) ?(?:{_EUR} ?)?{_SMALL})?(?: ?{_EUR})?"
)
# period -> (smallest, largest believable amount, words right after, words shortly before)
_PERIODS = {
    "month": (
        1_000,
        25_000,
        r"(?:im Monat|pro Monat|monatlich|per month|a month|monthly|p/m\b|/ ?(?:Monat|month))",
        r"(?:monatlich|monthly|Monatsgehalt)",
    ),
    "hour": (12, 200, r"(?:pro Stunde|per hour|an hour|hourly|/ ?(?:Stunde|Std|hour|h\b))", r"(?:Stundenlohn|hourly)"),
}
_SHORT_CONTEXT = re.compile(r"salary|compensation|remuneration|wage|gehalt|vergütung|stundenlohn|\bbrutto\b", re.I)


def _periodic(text: str) -> str | None:
    for match in _SHORT_PAY.finditer(text):
        found = match.group().strip()
        if not re.search(_EUR, found):
            continue
        if not _SHORT_CONTEXT.search(text[max(0, match.start() - 80) : match.end() + 40]):
            continue
        after = text[match.end() : match.end() + 25]
        before = text[max(0, match.start() - 30) : match.start()]
        # cents are not part of the amount that is range checked
        amounts = [int(re.sub(r"\D", "", re.sub(r"[.,]\d{2}(?!\d)", "", a))) for a in re.findall(_SMALL, found)]
        for period, (low, high, words_after, words_before) in _PERIODS.items():
            said = re.match(rf" ?(?:brutto |gross )?{words_after}", after, re.I) or re.search(
                words_before, before, re.I
            )
            if said and amounts and all(low <= amount <= high for amount in amounts):
                return f"{found} per {period}"
    return None
