"""The expressions a character can have, and what to use when one is missing."""

# name -> (fallback, what the AI tool should change in the base image)
_TABLE = {
    "deadpan": (None, ""),
    "smirk": ("deadpan", "the eyebrows and eyes to look smug and sarcastic, one eyebrow raised and eyes looking sideways"),
    "wink": ("deadpan", "the face to give a playful wink, with one eye closed"),
    "point": ("deadpan", "the eyebrows and eyes to look intense, and the free hand to point straight at the viewer"),
    "shrug": ("deadpan", "the eyebrows and eyes to look helpless, and the free hand to turn palm-up in a shrug"),
    "angry": ("smirk", "the eyebrows and eyes to look angry"),
    "shocked": ("point", "the eyes to be wide open and the eyebrows raised high, as if shocked"),
    "laughing": ("wink", "the eyes to be squeezed shut into happy curves, as if laughing hard"),
    "sad": ("shrug", "the eyebrows and eyes to look sad, with the inner ends of the eyebrows raised"),
    "confused": ("shrug", "the eyebrows to be uneven and the eyes puzzled, as if confused"),
    "thinking": ("deadpan", "the eyes to look up to one side, and the free hand to touch the chin"),
}

NAMES = list(_TABLE)
FALLBACK = {name: fb for name, (fb, _) in _TABLE.items() if fb}
CHANGES = {name: change for name, (_, change) in _TABLE.items()}
BLINKS_OFF = {"wink", "laughing"}


def resolve(name, available):
    """The closest expression to `name` that a character with `available` has."""
    while name and name not in available:
        name = FALLBACK.get(name)
    if name:
        return name
    return "deadpan" if "deadpan" in available else sorted(available)[0]
