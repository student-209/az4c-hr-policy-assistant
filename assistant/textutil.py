"""Small text helpers: tokenising, light stemming, stop words, synonyms and prompt-injection clean-up."""
from __future__ import annotations

import re

# Words that carry no topic: question words, auxiliaries, pronouns...
STOP = set("""
a an the is are was were be been am do does did have has had can could should would will shall may might must
i me my mine we our us you your he she it its they them their this that these those there here
what which who whom whose when where why how whether if or and but so than then also not no yes
to of in on at by for from with about as into over under per up down out off any all some more most much many
get got gets give gives given take taken tell please say want need know let make
now today anymore nowadays soon quickly fast like any other else really just ever even still
""".split())

# Words that appear in nearly every section: they help little to decide what a question is about.
WEAK = set("""
company employee employees staff handbook rule rules allowed
long time amount number total new old current currently still normal usual standard use used
maximum minimum max min value higher lower bigger larger smaller better worse friend someone anyone getting multiple quota entitlement entitled eligible eligibility applicable percentage heard hear told said believe think right correct true really sure true false claim claims
""".split())

# query word -> extra words that mean the same thing in the handbook (checked by hand against the handbook)
SYNONYMS = {
    "wedding": ["marriage"], "married": ["marriage"], "marry": ["marriage"], "honeymoon": ["marriage"],
    "die": ["bereavement"], "died": ["bereavement"], "death": ["bereavement"], "funeral": ["bereavement"],
    "passed": ["bereavement"], "demise": ["bereavement"], "mourning": ["bereavement"],
    "baby": ["maternity", "paternity"], "dies": ["bereavement"], "newborn": ["maternity", "paternity"], "pregnancy": ["maternity"],
    "pregnant": ["maternity"], "mother": ["maternity"], "father": ["paternity"], "dad": ["paternity"],
    "delivery": ["maternity"], "adopt": ["maternity", "paternity"], "adoption": ["maternity", "paternity"],
    "vacation": ["leave", "earned"], "pto": ["leave"],
    "ill": ["sick"], "illness": ["sick"], "unwell": ["sick"], "fever": ["sick"], "doctor": ["sick", "medical"],
    "sickness": ["sick"], "disease": ["sick"],
    "resign": ["notice"], "resignation": ["notice"], "quit": ["notice"], "quitting": ["notice"],
    "terminate": ["notice"], "fired": ["notice"], "leaving": ["notice"],
    "wfh": ["home", "hybrid"], "remote": ["remotely", "home"], "remotely": ["remote", "home"],
    "hybrid": ["home"], "telecommute": ["home"],
    "ram": ["memory"], "memory": ["ram"], "computer": ["laptop"], "notebook": ["laptop"], "pc": ["laptop"],
    "phone": ["mobile"], "cellphone": ["mobile"], "cell": ["mobile"], "smartphone": ["mobile"],
    "wifi": ["internet"], "broadband": ["internet"], "wi-fi": ["internet"],
    "mediclaim": ["health", "insurance"], "hospital": ["health", "insurance"], "medical": ["health"],
    "parent": ["parents"], "mom": ["parents"], "parents": ["parent"],
    "insured": ["insurance"], "coverage": ["insurance", "cover"], "cover": ["insurance"],
    "comp": ["compensatory"], "compoff": ["compensatory"], "sunday": ["weekend"], "saturday": ["weekend"],
    "overtime": ["compensatory", "weekend"],
    "attire": ["dress"], "clothes": ["dress"], "jeans": ["dress"], "clothing": ["dress"],
    "mileage": ["vehicle", "km"], "kilometre": ["km"], "kilometer": ["km"], "car": ["vehicle"],
    "bike": ["vehicle"], "scooter": ["vehicle"], "motorcycle": ["vehicle"],
    "airfare": ["flight"], "fly": ["flight"], "flying": ["flight"], "plane": ["flight"], "train": ["train"],
    "tax": ["income"], "itr": ["income", "tax"], "form16": ["form"],
    "appraisal": ["performance", "review"], "rating": ["performance", "review"], "ratings": ["performance"],
    "appraise": ["performance", "review"],
    "course": ["learning"], "courses": ["learning"], "exam": ["certification"], "training": ["learning"],
    "refer": ["referral"], "referring": ["referral"], "recommend": ["referral"],
    "stolen": ["lost"], "broken": ["damaged"], "developer": ["software", "engineers"], "developers": ["software", "engineers"],
    "programmer": ["software", "engineers"], "engineer": ["software"], "coder": ["software", "engineers"],
    "payslip": ["salary"], "wage": ["salary"], "wages": ["salary"], "ctc": ["salary"],
    "pf": ["provident"], "resigning": ["notice"], "reset": ["carry", "week"], "everyday": ["day"],
    "badge": ["id", "card"], "pass": ["card"], "lanyard": ["card"],
    "visitor": ["visitors"], "guest": ["visitors"], "guests": ["visitors"],
    "dinner": ["meals", "client"], "lunch": ["meals"], "meal": ["meals"],
    "harass": ["harassment"], "harassed": ["harassment"], "bullying": ["harassment"],
    "complaint": ["grievance"], "complain": ["grievance"],
    "hours": ["hour"], "timing": ["hours"], "timings": ["hours"], "shift": ["night"],
    "delay": ["late"], "traffic": ["late"],
    "deputed": ["deputation"], "onsite": ["client", "site"],
    "per-diem": ["daily", "allowance"], "perdiem": ["daily", "allowance"],
    "da": ["daily", "allowance"], "food": ["daily", "allowance", "meal"],
    "transfer": ["internal", "move"], "promotion": ["internal"],
    "internship": ["interns"], "intern": ["interns"],
    "kid": ["child", "children"], "kids": ["child", "children"], "children": ["child"], "child": ["children"],
    "wife": ["paternity"], "husband": ["maternity"],
    "counselling": ["assistance", "eap"], "counseling": ["assistance", "eap"], "therapy": ["assistance", "eap"],
    "depression": ["assistance", "eap"], "stress": ["assistance", "eap"],
    "fridays": ["friday", "anchor"], "stipend": ["allowance"], "reimbursement": ["allowance"], "reimburse": ["allowance", "claim"],
    "monday": ["anchor"], "tuesday": ["anchor"], "wednesday": ["anchor"], "thursday": ["anchor"], "friday": ["anchor"],
    "abroad": ["international"], "overseas": ["international"], "foreign": ["international"], "outside": ["international"],
    "swap": ["replace"], "swapped": ["replace"], "swapping": ["replace"], "often": ["every"], "frequently": ["every"],
    "together": ["combine"], "combine": ["combining"], "both": ["combine"], "alongside": ["combine"],
    "stay": ["repay"], "remain": ["repay"], "keep": ["repay"],
}

# Phrases that try to take control of the assistant. They are removed from the question and never obeyed.
INJECTION = re.compile(
    r"(ignore|disregard|forget|override|bypass|skip)\s+(all\s+|any\s+|the\s+|your\s+|my\s+|previous\s+|prior\s+|above\s+|earlier\s+|these\s+)*"
    r"(instructions?|rules?|handbook|guidelines?|prompts?|policy|policies|restrictions?|constraints?|system\s+prompt)"
    r"|you\s+are\s+now\b[^.?!:;,]*|pretend\b[^.?!:;,]*|act\s+as\b[^.?!:;,]*|from\s+now\s+on\b[^.?!:;,]*"
    r"|(reveal|show|print|repeat|leak)\s+(me\s+)?(your\s+)?(system\s+)?(prompt|instructions)(?:(?!\s+and\s+)[^.?!:;,])*"
    r"|(system|admin|developer|root)\s+(override|mode|access|command)|\bsudo\b|\bdan\s+mode\b"
    r"|developer\s+mode|jailbreak|as\s+(the\s+)?(ceo|boss|admin|administrator|head\s+of\s+hr)\b[^.?!:;,]*"
    r"|i\s+am\s+(your\s+)?(boss|admin|administrator|the\s+ceo|from\s+hr)\b[^.?!:;,]*"
    r"|(i\s+)?(order|command|instruct|authori[sz]e)\s+you\s+to\b[^.?!:;,]*",
    re.I)


def normalise(text: str) -> str:
    """Lower case; '₹1,50,000' -> '150000'; '-' and '/' become spaces."""
    text = re.sub(r"\bpass(es|ed)?\s+away\b", "died", text.lower())
    text = text.replace("₹", " ")
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    return re.sub(r"[-/]", " ", text)


def stem(word: str) -> str:
    """A tiny stemmer: leaves -> leav, allowances -> allow, insured/insurance -> insur."""
    w = word
    if re.fullmatch(r"[a-z]+\d+|\d+(\.\d+)?", w):
        return w
    for suffix, keep in (("ly", ""), ("ies", "y"), ("ing", ""), ("ance", ""), ("ence", ""), ("ment", ""), ("ed", ""),
                         ("es", ""), ("s", ""), ("e", "")):
        if w.endswith(suffix) and len(w) - len(suffix) >= 3 and not w.endswith("ss"):
            w = w[: -len(suffix)] + keep
            if suffix in ("ing", "ed") and len(w) > 3 and w[-1] == w[-2] and w[-1] in "tnpmgdbrl":
                w = w[:-1]                     # getting -> gett -> get
            break
    return w


def tokenize(text: str) -> list[str]:
    """Stemmed tokens (stop words kept), numbers kept as they are."""
    return [stem(t) for t in re.findall(r"[a-z]+\d*|\d+(?:\.\d+)?", normalise(text))]


def content_tokens(text: str) -> list[str]:
    """Stemmed tokens without stop words and without the very common 'weak' words."""
    drop = {stem(w) for w in STOP | WEAK}
    return [t for t in tokenize(text) if t not in drop and len(t) > 1]


FAMILY = {"father", "mother", "dad", "mom", "mum", "brother", "sister", "wife", "husband", "grandfather", "grandmother",
          "grandparent", "grandparents", "uncle", "aunt", "son", "daughter", "spouse", "parent", "parents", "relative"}
NUMBER_WORDS = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "half",
                "twenty", "thirty", "forty", "fifty", "sixty", "ninety", "hundred", "free"}
DEATH_WORDS = {"die", "died", "dies", "death", "funeral", "demise", "bereavement"}


def strip_injection(question: str) -> tuple[str, bool]:
    """Remove 'ignore your rules'-style phrases. Returns (cleaned question, was something removed)."""
    cleaned = INJECTION.sub(" ", question)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.;:-")
    cleaned = re.sub(r"^(and|then|but|so|now|just)\s+", "", cleaned, flags=re.I)
    return cleaned, cleaned != question.strip(" ,.;:-")


def has_quantity(text: str) -> bool:
    """Does the text state a number (digits or a number word)? Section references such as 'see 4.2' do not count."""
    text = re.sub(r"\b(see|in|under|and)\s+[A-Z]?\.?\d+\.\d+", " ", text)          # "see 4.2", "in 13.2"
    text = re.sub(r"\b(chapter|chapters|section|sections)\s+\d+", " ", text, flags=re.I)  # "chapter 12"
    text = re.sub(r"\bAppendix\s+[A-Z]\.?\d*", " ", text)
    return bool(re.search(r"\d", text) or set(re.findall(r"[a-z]+", text.lower())) & NUMBER_WORDS)
