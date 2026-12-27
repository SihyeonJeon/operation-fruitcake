"""An invented household. Every name and gift here is made up."""
import sys

from .agent import Agent
from .gateway import GatewayError

PEOPLE = [
    ("Aunt Marigold", ["family"], "watercolours, birdwatching", [("birthday", "2027-03-02")]),
    ("Uncle Thaddeus", ["family"], "model trains, crossword books", []),
    ("Cousin Ottilie", ["family"], "running, hiking, trail snacks", [("birthday", "2027-04-19")]),
    ("Grandma Philippa", ["family"], "word puzzles, warm slippers, tea", [("birthday", "2027-02-11")]),
    ("Barnaby Quill", ["work"], "coffee, desk gadgets", [("leaving party", "2027-01-15")]),
    ("Priyanka Vole", ["work"], "baking, waffles, brunch for a crowd", [("birthday", "2027-01-22")]),
    ("Desmond Fipps", ["work", "running club"], "running, yoga, stretching", [("birthday", "2027-02-06")]),
    ("Lupe Tansy", ["choir"], "candles, long baths, skin care", [("birthday", "2027-01-30")]),
    ("Horatio Bligh", ["choir"], "video games, headphones, gadgets", [("birthday", "2027-02-20")]),
    ("Wilhelmina Crumb", ["neighbours"], "cooking gadgets, bread, breakfast", [("housewarming", "2027-01-17")]),
    ("Ignatius Moss", ["neighbours", "choir"], "camping, hiking, campfire coffee", [("birthday", "2027-05-08")]),
    ("Fenella Droop", ["book club"], "scarves, jewellery, bright colours", [("birthday", "2027-01-28")]),
]
GIFTS = [
    # item, giver, store, received, present, what the owner said
    ("waffle maker shaped like a moose", "Aunt Marigold", "Target", "2026-12-25", ["Uncle Thaddeus", "Grandma Philippa"],
     "She remembered I like breakfast. I own two waffle makers."),
    ("singing trout wall plaque", "Uncle Thaddeus", "Walmart", "2026-12-25", ["Aunt Marigold", "Cousin Ottilie"],
     "He laughed until he cried when it sang."),
    ("wireless earbuds", "Barnaby Quill", "Best Buy", "2026-12-18", ["Priyanka Vole"], "Same pair I already use."),
    ("leopard print yoga leggings", "Cousin Ottilie", "lululemon", "2026-12-25", ["Aunt Marigold"], "Wrong size, brave pattern."),
    ("glitter bath and body set", "Priyanka Vole", "Ulta", "2026-12-18", ["Barnaby Quill"], "Everything I own would sparkle."),
    ("neon running shoes", "Desmond Fipps", "Nike", "2026-12-20", [], "He wants me to join his club."),
    ("camping hammock", "Ignatius Moss", "REI", "2026-12-24", ["Horatio Bligh"], "I sleep indoors."),
    ("sequined scarf with bells", "Grandma Philippa", "Macy's", "2026-12-25", ["Aunt Marigold", "Uncle Thaddeus"],
     "She picked it because I sing."),
    ("phone case with a plush reindeer", "Horatio Bligh", "Apple", "2026-12-22", ["Lupe Tansy"], "It doesn't fit in a pocket."),
    ("farming game, digital gift", "Lupe Tansy", "Xbox", "2026-12-24", [], "I don't own an Xbox."),
    ("smart mug that glows", "Wilhelmina Crumb", "Amazon", "2026-12-23", [], "It needs an app to hold coffee."),
    ("pine candle the size of a bucket", "Fenella Droop", "", "2026-12-21", [], "It smells like a hardware store."),
]


def plant(agent, work_out=True):
    """Puts the ledger back to the start and works every gift out again."""
    problems = []
    agent.records.clear()
    agent.disk.clear()
    agent.waiting.clear()
    try:
        agent.memory.forget("people")
    except GatewayError as error:
        problems.append(str(error))
    for name, circles, likes, occasions in PEOPLE:
        agent.records.save_person(name, circles, likes, [{"name": n, "date": d} for n, d in occasions])
    id_of = {p["name"]: p["id"] for p in agent.records.people()}
    ids = []
    for item, giver, store, received, present, said in GIFTS:
        ids.append(agent.records.add_gift(item, id_of[giver], store, received, [id_of[n] for n in present], said))
        agent.records.note(ids[-1], "added", {"giver": giver})
    try:
        agent.remember_people()
    except GatewayError as error:
        problems.append(str(error))
    if work_out:
        for id in ids:
            problems.append(agent.work_out(id))
    problems.append(agent.waker.sync())
    return sorted({p for p in problems if p})


if __name__ == "__main__":
    for problem in plant(Agent(), work_out="--bare" not in sys.argv):
        print(problem)
