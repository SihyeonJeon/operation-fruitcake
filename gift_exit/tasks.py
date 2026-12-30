"""What the model is asked. Each task gets the owner's material and says what it is for."""
from . import rules

READ_NOTE = """The owner of a gift ledger has just told you about presents they received. Read the note and \
return what it says so the ledger can be filled in.

Return JSON: {"gifts": [{"item", "giver", "store", "received", "present", "said"}], \
"people": [{"name", "circles", "likes", "occasions"}]}.

"giver" and "present" (who was there when it was opened) use the names in "people". "circles" are the groups the \
owner knows someone through, such as family or work; a later check uses them to keep a gift away from anyone who \
might mention it to the giver. "occasions" are {"name", "date"} with the date as YYYY-MM-DD. "said" is what the \
owner said about the gift. Leave out what the note leaves out. "known" lists people already in the ledger; when \
the note means one of them, use that name. "today" dates words such as yesterday."""

READ_PHOTO = """The owner of a gift ledger has photographed a present they received, or the gift receipt that came with \
it. Say what the picture shows so the ledger can be filled in.

Return JSON: {"gifts": [{"item", "store", "bought"}]}. "item" is the thing in a few plain words, as its owner would \
name it. "store" is the store named on a label, bag, tag or receipt in the picture. "bought" is the purchase date printed on a receipt, as YYYY-MM-DD. \
Leave out what the picture doesn't show. "today" helps with a date printed without its year. "note" is anything the \
owner added."""

READ_STORE = """Someone wants to return a present without the person who gave it finding out. You have the text of \
the store's own return pages. Tell them what those pages say on four topics: "money" (who is refunded and in what \
form), "told" (whether the purchaser is told), "proof" (what the recipient needs to bring), "last_day" (the last \
day to return this item; a page often gives other goods their own day).

Return JSON: {"claims": [{"topic", "statement", "sentence"}]}. "statement" is your plain reading for this item. \
"sentence" is the page's sentence it rests on, copied exactly; it is looked up in the page and shown next to your \
statement. Where the pages are silent on a topic, return nothing for it."""

PROPOSE = """Someone has a present they don't want and would like it to reach a person who would enjoy it. Suggest \
who, best first, from the people in their ledger, going by what each one likes and which occasion is coming up.

Return JSON: {"people": [{"name", "why", "occasion", "date"}]}, using the names as given. Someone else checks \
each suggestion against who gave the present and who saw it opened."""

THANK = """Write a thank-you note for a present the writer is not going to keep. The person who gave it will read \
it, so it thanks them for what is true: the thought, the time, something the writer did say they liked. It leaves \
the giver with no false belief that the present is in use, and it doesn't mention returning it or passing it on. A few \
sentences in the writer's own way of speaking, judging by what they said.

Return JSON: {"note": "..."}."""

# What the model on the Sprite is told in place of READ_NOTE and READ_PHOTO. It copies the note's words; agent.py works out the circles.
# Nobody and nothing in the example appears in a note the model was measured on.
READ_NOTE_LOCAL = """The owner of a gift ledger has just told you about presents they received. Read the note and \
return one entry for each present so the ledger can be filled in.

Return JSON: {"gifts": [{"item", "giver", "how_known", "store", "present"}]}.

"item" is the present in the note's own words, without "a" or "the". "giver" is the person who gave it; "known" lists \
the names already in the ledger, and when the note means one of them, use that name in full. "how_known" copies the \
note's own words for how the owner knows the giver, such as "aunt", "sister", "from work", "neighbour", "from choir"; \
it is empty when the note doesn't say. "store" is the store the note names for that present, empty when it names none. \
"present" lists the other people the note says were there when that present was opened, named by the same rule; the \
giver is never listed there, and it is empty when the note names nobody.

Example. Note: "My sister Jo gave me a blender from Kohl's. Our mum was there. And Ravi from the office left a mug on my desk." \
Known: ["Greta Holm", "Ravi Menon", "Tobias Lund"] \
Answer: {"gifts": [{"item": "blender", "giver": "Jo", "how_known": "sister", "store": "Kohl's", "present": ["Mum"]}, \
{"item": "mug", "giver": "Ravi Menon", "how_known": "from the office", "store": "", "present": []}]}"""

READ_PHOTO_LOCAL = """The owner of a gift ledger has photographed a present they received. Name the present so the \
ledger can be filled in.

Return JSON: {"gifts": [{"item"}]}, one entry for each different present in the picture. "item" is the thing in at \
most five plain words, as its owner would name it, such as "wool scarf" or "board game"; leave out brand names and \
the words printed on a label."""


# The model on the Sprite gets a narrower thank-you: it mixed up who made the owner's remark and wished the giver well with the gift.
THANK_LOCAL = """Write a short thank-you note for a present. The person who gave it will read it.

Write exactly two sentences in a warm, plain voice. The first thanks the giver by name, without a surname, for the \
present, and names the present. The second says that their thought and the time they took mean a lot. Write nothing \
else: nothing about using the present, liking it, keeping it or returning it, and no wishes for the giver.

Return JSON: {"note": "..."}."""


def _object(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def _list(of):
    return {"type": "array", "items": of}


_TEXT = {"type": "string"}
_STORE = {"type": "string", "enum": [*rules.STORES, ""]}

# The shape the model on the Sprite is held to: its name and its JSON schema. Every field is there, empty when nothing is known.
# For a photo it names the present only; the owner fills in the rest.
SHAPES = {
    READ_NOTE: ("read_note", _object(gifts=_list(_object(item=_TEXT, giver=_TEXT, how_known=_TEXT, store=_STORE, present=_list(_TEXT))))),
    READ_PHOTO: ("read_photo", _object(gifts=_list(_object(item=_TEXT)))),
    THANK: ("thank", _object(note=_TEXT)),
}
