"""Local, idempotent masking of contact and sensitive-number patterns.

Use for untrusted traveler text before any remote model boundary, not for an
administrator-reviewed source record. This is pattern-based minimization, not
an assertion that all personal information (e.g. names) can be detected.
"""
import re


# Contact/credential values use ASCII identifiers. Unicode \w would also treat
# Korean particles as part of the identifier, missing e.g. "a@example.com으로".
_EMAIL = re.compile(r"(?<![A-Z0-9._%+-])[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}(?![A-Z0-9_-])", re.I)
_PHONE = re.compile(
    r"(?<!\d)(?:(?:\+82[ .-]?(?:0)?(?:1[016789]|2|[3-6]\d|70)[ .-]?\d{3,4}[ .-]?\d{4})"
    r"|(?:0(?:1[016789]|2|[3-6]\d|70)[ .-]?\d{3,4}[ .-]?\d{4})"
    r"|(?:\+\d{1,3}[ .-]\(?\d{1,4}\)?(?:[ .-]\d{2,4}){2,4})"
    r"|(?:\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}))(?!\d)"
)
_RESIDENT_ID = re.compile(r"(?<!\d)\d{6}[ -]?[1-8]\d{6}(?!\d)")
_SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
_LABELED_ID = re.compile(
    r"(?P<label>여권(?:번호)?|계좌(?:번호)?|카드\s*번호|주민등록(?:번호)?|외국인등록(?:번호)?|"
    r"passport(?:\s*(?:no\.?|number))?|(?:bank\s*)?account(?:\s*(?:no\.?|number))?|"
    r"credit\s*card(?:\s*number)?|social\s*security(?:\s*number)?)"
    r"(?P<gap>\s*(?:은|는|이|가|is)?\s*[:=#]?\s*)"
    r"(?P<value>[A-Z]\d[A-Z\d]{4,11}|\d[\d -]{4,24}\d)(?![A-Z\d])", re.I)
_CARD = re.compile(r"(?<![A-Za-z0-9_])(?:\d[ -]?){12,18}\d(?![A-Za-z0-9_])")
_CREDENTIAL = re.compile(r"(?<![A-Za-z0-9_])(?:sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{16,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)(?![A-Za-z0-9_])")


def _card_replacement(match):
    digits = re.sub(r"\D", "", match.group())
    # Long card numbers need a checksum; dates, prices, coordinates and IDs of
    # official documents must not be silently interpreted as credit cards.
    total = 0
    for index, value in enumerate(reversed(digits)):
        number = int(value) * (2 if index % 2 else 1)
        total += number - 9 if number > 9 else number
    return "[PAYMENT_NUMBER]" if total % 10 == 0 and len(set(digits)) > 1 else match.group()


def mask_user_text(text: str) -> str:
    if not isinstance(text, str):
        raise TypeError("Text must be a string")
    text = _CREDENTIAL.sub("[CREDENTIAL]", text)
    text = _EMAIL.sub("[EMAIL]", text)
    text = _LABELED_ID.sub(lambda match: match['label'] + match['gap'] + "[SENSITIVE_NUMBER]", text)
    text = _RESIDENT_ID.sub("[IDENTITY_NUMBER]", text)
    text = _SSN.sub("[IDENTITY_NUMBER]", text)
    text = _PHONE.sub("[PHONE]", text)
    return _CARD.sub(_card_replacement, text)
