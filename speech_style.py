import re


def polish_for_speech(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""

    text = re.sub(r"https?://\S+", "that link", text)
    text = re.sub(r"\[(.*?)\]\([^)]*\)", r"\1", text)
    text = text.replace("_", " ")
    text = re.sub(r"\s+", " ", text).strip()

    # Remove conversational filler and compress the message into direct spoken speech.
    filler_patterns = [
        r"\buh\b",
        r"\bumm\b",
        r"\bwell\b",
        r"\bso\b",
        r"\bactually\b",
        r"\bpretty much\b",
        r"\bkind of\b",
        r"\bsort of\b",
        r"\bI mean\b",
        r"\byou know\b",
        r"\bI guess\b",
        r"\bI think\b",
        r"\bprobably\b",
        r"\bmaybe\b",
        r"\bI’m going to\b",
        r"\bI am going to\b",
        r"\bI will\b",
    ]
    for pattern in filler_patterns:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)

    replacements = [
        (r"\bI hit a problem with\b", "I ran into a problem with"),
        (r"\bI am switching approach now\b", "I’m adjusting the approach"),
        (r"\bI am switching approach\b", "I’m adjusting the approach"),
        (r"\bI’m switching approach now\b", "I’m adjusting the approach"),
        (r"\bI’m switching approach\b", "I’m adjusting the approach"),
        (r"\bI’m adjusting the approach now\b", "I’m adjusting the approach"),
        (r"\bI am adjusting the approach now\b", "I’m adjusting the approach"),
        (r"\bI am\b", "I’m"),
        (r"\bI will\b", "I’ll"),
        (r"\bsir\b", ""),
        (r"\s+", " "),
    ]

    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    text = re.sub(r"^\s*[,;:\-]+\s*", "", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)

    trailing_filler_patterns = [
        r"(?i)\s*(?:let\s+me\s+know\s+if\s+you\s+(?:need|want)\s+anything\s+else|happy\s+to\s+help\s+if\s+you\s+(?:need|want)\s+anything\s+else|happy\s+to\s+help|glad\s+to\s+help|always\s+happy\s+to\s+help|if\s+you\s+(?:need|want)\s+anything\s+else|anything\s+else\s+(?:i\s+can\s+help\s+with|i\s+can\s+do)|take\s+care|goodbye)\s*[.!?]*\s*$",
    ]
    for pattern in trailing_filler_patterns:
        text = re.sub(pattern, "", text)

    text = re.sub(r"\b(?:okay|ok|alright|all right|sure|got it|gotcha|right|fine)\b[.!?]*\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"([.!?]){2,}", r"\1", text)
    text = re.sub(r"[,;:\s]+$", "", text)
    if text and text[-1] not in ".!?" and not text.endswith("..."):
        text = text + "."
    text = re.sub(r"\b(\.\s){2,}", ". ", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    if len(text) > 240:
        text = text[:237].rstrip() + "..."
    return text.strip()
