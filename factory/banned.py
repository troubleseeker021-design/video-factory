"""One shared banned-animal rule for every content maker (owner, 26 Dec): no pigs, piglets, hogs, boars or
guinea pigs - English, Hinglish and Hindi spellings. Words like pigeon, hedgehog or keyboard are not matched."""
import json
import re

BANNED_RE = re.compile(
    r"\b(?:guinea[\s_-]*pig(?:s|gy|gies)?|guineapigs?|gini[\s_-]*pigs?|cav(?:y|ies)|pig(?:s|let|lets|gy|gies)?"
    r"|hogs?|warthogs?|wild[\s_-]*boars?|boars?|swine"
    r"|peccar(?:y|ies)|babirusas?|suar(?:s|on)?|suwar|sooar|suar[\s_-]*ka[\s_-]*bachcha)\b"
    r"|सूअर|सुअर|सूअरों|सुअरों|गिनी[\s-]*पिग|जंगली\s*सूअर", re.I)


def banned(obj):
    """True if a script / plan / text mentions a banned animal anywhere."""
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    return bool(BANNED_RE.search(text or ""))
