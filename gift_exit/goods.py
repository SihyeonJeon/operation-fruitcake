"""Whose last day is it? A store's page gives different days to different goods. This file reads
which goods a sentence names and compares them with the gift, as far as plain words allow."""
import re

# kind: (words that name it, the wider kind it belongs to)
KINDS = {
    "electronics": (r"electronics?|entertainment", None),
    "computers, screens and cameras": (r"televisions?|tvs?|laptops?|computers?|tablets?|cameras?|gps|smart ?watch(?:es)?",
                                       "electronics"),
    "headphones": (r"earbuds?|earphones?|headphones?|headsets?|speakers?", "electronics"),
    "Apple or Beats products": (r"apple|beats|airpods?|iphones?|ipads?|macbooks?", "electronics"),
    "phones": (r"(?:smart)?phones?|cellular", "electronics"),
    "phone accessories": (r"phone (?:case|cover|charger|stand)s?|chargers?", "electronics"),
    "video games": (r"video ?games?|(?<!board )(?<!card )games?|consoles?", "electronics"),
    "appliances": (r"appliances?|waffle (?:maker|iron)s?|toasters?|blenders?|coffee ?makers?|air fryers?|vacuums?", None),
    "kitchen goods": (r"kitchen\w*|cookware|mugs?|pans?|knives|waffle (?:maker|iron)s?|toasters?|blenders?", None),
    "clothing": (r"apparel|clothing|clothes|leggings|scar(?:f|ves)|shirts?|sweaters?|jackets?|socks?|pants|dress(?:es)?|"
                 r"hats?|gloves?|pyjamas|pajamas|underwear|swimwear", None),
    "shoes": (r"shoes?|footwear|sneakers?|boots?|slippers?", None),
    "beauty products": (r"beauty|cosmetics?|make-?up|skin ?care|fragrances?|perfumes?|bath|body (?:set|lotion|wash)", None),
    "jewelry and watches": (r"jewell?ery|watch(?:es)?|rings?|necklaces?|earrings?|bracelets?", None),
    "holiday decorations": (r"(?:holiday|christmas|seasonal)[\w ]* d[eé]cor\w*|artificial trees?|ornaments?", None),
    "home decor": (r"d[eé]cor|decorations?|plaques?|candles?|vases?|wall art|picture frames?", None),
    "rugs": (r"rugs?", None), "lighting": (r"lighting|lamps?|lights", None),
    "furniture": (r"furniture|sofas?|chairs?|mattress(?:es)?", None),
    "camping gear": (r"camping|hammocks?|tents?|sleeping bags?|backpacks?", None),
    "bikes": (r"(?:e-)?bikes?|bicycles?", None),
    "toys": (r"toys?|board games?|puzzles?|dolls?|trading cards?", None),
    "books, music and films": (r"books?|dvds?|cds?|vinyl|movies?", None),
    "eyewear": (r"eyewear|(?:sun)?glasses", None),
    "food": (r"food|grocery|groceries|chocolates?|wine|alcohol", None),
    "plants": (r"plants?|flowers?|trees", None),
}
# How a thing was bought or by whom. The ledger doesn't hold that.
CHANNEL = re.compile(r"doordash|instagram|target plus|marketplace|\bpartners?\b|backstage|\bEBT\b|"
                     r"circle™? card|\bused gear\b|re/supply|pre-owned|wish lists?|registr\w+|finish line|third-party seller", re.I)
# Wording that speaks for the store as a whole.
GENERAL = re.compile(
    r"\b(?:most|all|any|every|eligible)\b[^.,:;()]{0,40}\b(?:items?|products?|merchandise|purchases?)\b|"
    r"\bpurchases made\b|\breturns of items\b|^(?:if you (?:are|'re) not a member, |non-members: )?you (?:can|may) return "
    r"(?:or exchange|items)\b|^gifts may\b|^returns with a gift receipt\b|\breturn or exchange products purchased\b", re.I)
LEFT_OUT = re.compile(r"\((?:excluding|except(?: for)?|not including)\b[^)]*\)|\b(?:excluding|except for|not including|other than)\b.*",
                      re.I | re.S)


def kinds(text):
    found = {k for k, (words, _) in KINDS.items() if re.search(rf"(?<!\w)(?:{words})(?!\w)", text, re.I)}
    if "phone accessories" in found:
        found.discard("phones")
    if "holiday decorations" in found:
        found.discard("home decor")
    return found


def _wider(kind):
    while kind:
        yield kind
        kind = KINDS[kind][1]


def _match(gift, named):
    """'same', 'other' or 'open' for one kind of gift against one kind in a sentence."""
    if named in _wider(gift):
        return "same"
    if gift in _wider(named) or named == "Apple or Beats products" and "electronics" in _wider(gift):
        return "open"  # a pair of earbuds may be Apple's; the ledger doesn't say
    return "other"


def _compare(gifts, named):
    found = {_match(g, n) for g in gifts for n in named}
    return "same" if "same" in found else "open" if "open" in found or not gifts else "other"


def covers(sentence, item, store=""):
    """('yes' | 'no' | 'unsure', why): whether a sentence about the last day speaks of this gift."""
    channel = CHANNEL.search(sentence)
    named_by_store = {"Ulta": "Ulta Beauty"}.get(store, store)
    text = re.sub(re.escape(named_by_store), " ", sentence, flags=re.I) if store else sentence
    out = " ".join(LEFT_OUT.findall(text))
    main, gift = kinds(LEFT_OUT.sub(" ", text)), kinds(item)
    listed = lambda some: " and ".join(sorted(some))
    if main:
        fit = _compare(gift, main)
        if fit == "other":
            return "no", f"It is about {listed(main)}."
        if fit == "open":
            return "unsure", f"It is about {listed(main)}, and the words for this gift don't settle whether it is one."
    left = kinds(out)
    if left and gift:
        fit = _compare(gift, left)
        if fit == "same":
            return "no", f"It leaves out {listed(left & {w for g in gift for w in _wider(g)})}."
        if fit == "open":
            return "unsure", f"It leaves out {listed(left)}, and the words for this gift don't settle whether it is one."
    if channel:
        return "unsure", f"It speaks of one way of buying ({channel.group(0)}), and the ledger doesn't hold how this was bought."
    if main:
        return "yes", f"It names {listed(main)}."
    if GENERAL.search(text):
        if out:
            return "yes", "It speaks of the store's goods in general and names exceptions."
        return "yes", "It speaks of the store's goods in general."
    return "unsure", "The sentence doesn't say which goods it means."
