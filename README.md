# gift-exit

A personal agent for the presents its owner did not want. Tell it who gave you what. For each present it finds:

- the way back to the store that leaves the giver out of the refund, and the last day for it;
- a person outside the giver's circles who would like the thing, with the occasion and the date;
- a draft of the thank-you note.

It runs on a Fly.io Sprite, sleeps, and wakes on the days that matter for a present that is still undecided.

Live, with an invented household: https://gift-exit-cag74.sprites.app

## Two rules that code decides

**A store's rule needs the store's own sentence.** The agent fetches the store's return pages and keeps the bytes. Every
statement about a store is shown with a sentence located word for word in those bytes, with the address and the time of
the fetch (`gift_exit/pages.py`, `gift_exit/rules.py`). A quotation with one changed number fails, and the answer
becomes "The store's page does not say." A fragment comes back as the page's whole sentence, so a missing "not" shows.
Accounts from Reddit appear under their own heading with date and points.

**A present never travels back toward its giver.** The giver, anyone who shares a circle with them and anyone who saw
the present opened are refused, and the page says why (`gift_exit/circles.py`). A person with no circle on record is
refused too. The same check runs again when you record giving the present away.

## What each part does

| Part | Job |
| --- | --- |
| Sprite disk | One SQLite file with people, presents and every decision, plus the fetched pages |
| `sprite-env automation` | One wake-up a week before the last day, or on the day a present is due to go out. Set and deleted from inside the Sprite, with no token on it |
| Pinecone connector | Store sentences, searched in the owner's words, and people's likes, matched against a present. People are stored there as a number and what they like |
| Model connector (OpenRouter or Gemini) | Reads a note, reads a store's pages, suggests people, drafts the thank-you |
| Deepgram connector | Turns a voice memo into a note |
| Box connector | Keeps photos and paperwork. Without it they stay on the Sprite's disk |

The agent asks the gateway which connectors it has been granted and uses those. The live page lists the ones that are
not connected. Without a model, presents are entered in a form, word patterns pick the store sentences, and Pinecone
ranks the people.

## Stores

29 US stores are listed in `gift_exit/data/stores.json`. The agent sends one plain request under its own name,
`gift-exit/0.1`. On 2026-12-26 a Sprite in Virginia read 24 of them. Amazon, Kohl's, Lowe's and Sephora answered 403, and
Nordstrom sent a page without its text. For those the agent says it could not read the page. For all but Lowe's it also shows
sentences copied from the page earlier that day on another machine, marked with the time.

## Run it

Python 3.12 or later and `curl`. There is nothing to install.

```sh
python3 -m unittest            # no network needed
python3 -m gift_exit.seed      # plants the invented household
python3 -m gift_exit.app       # http://localhost:8080
```

On a Sprite, put the files in `/home/sprite/gift-exit`, then:

```sh
sudo cp deploy/gift-exit.service /etc/systemd/system/
sudo systemctl enable --now gift-exit
```

Grant the Pinecone connector to the Sprite's name in the Fly.io dashboard. For the model, grant the connector and set
`GIFT_EXIT_MODEL` in the unit to the model's name.

The tests for the model, Deepgram and Box use hand-written fixtures in `tests/fixtures`; their names say so.
