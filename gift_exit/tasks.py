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

# Both are appended to READ_NOTE for the model on the Sprite. Nobody and nothing in the example appears in a note the model was measured on.
READ_NOTE_HERE = """"people" holds only the people the note names, so anyone in "known" whom the note doesn't name stays out of it. \
"circles": the group the owner knows the person through; use "unknown" when the note gives no hint."""

READ_NOTE_EXAMPLE = """Example. Note: "My sister Jo gave me a blender from Kohl's. Our mum was there. And my boss Ravi left a mug on my desk." \
Known: [{"name": "Greta Holm", "circles": ["tennis"]}, {"name": "Ravi Menon", "circles": ["work"]}, {"name": "Tobias Lund", "circles": ["family"]}] \
Answer: {"gifts": [{"item": "blender", "giver": "Jo", "store": "Kohl's", "received": "", "present": ["Mum"], "said": ""}, \
{"item": "mug", "giver": "Ravi Menon", "store": "", "received": "", "present": [], "said": ""}], \
"people": [{"name": "Jo", "circles": ["family"], "likes": "", "occasions": []}, \
{"name": "Mum", "circles": ["family"], "likes": "", "occasions": []}, \
{"name": "Ravi Menon", "circles": ["work"], "likes": "", "occasions": []}]}"""


def _object(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def _list(of, **more):
    return {"type": "array", "items": of, **more}


_TEXT = {"type": "string"}
_STORE = {"type": "string", "enum": [*rules.STORES, ""]}
_DAY = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
_DAY_OR_NONE = {"type": "string", "pattern": r"^(\d{4}-\d{2}-\d{2})?$"}

# The shape the model on the Sprite is held to: its name and its JSON schema. Every field is there, empty when nothing is known,
# except circles, which then say "unknown". For a photo it names the present only; the owner fills in the rest.
SHAPES = {
    READ_NOTE: ("read_note", _object(
        gifts=_list(_object(item=_TEXT, giver=_TEXT, store=_STORE, received=_DAY_OR_NONE, present=_list(_TEXT), said=_TEXT)),
        people=_list(_object(name=_TEXT, circles=_list(_TEXT, minItems=1), likes=_TEXT, occasions=_list(_object(name=_TEXT, date=_DAY)))))),
    READ_PHOTO: ("read_photo", _object(gifts=_list(_object(item=_TEXT)))),
    THANK: ("thank", _object(note=_TEXT)),
}
