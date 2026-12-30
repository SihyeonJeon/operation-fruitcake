# Operation Fruitcake

A personal agent for the presents its owner did not want. Tell it who gave you what. For each present it finds:

- the way back to the store that leaves the giver out of the refund, and the last day for it;
- a person outside the giver's circles who would like the thing, with the occasion and the date;
- a draft of the thank-you note, when you ask for one.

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

## Check a sentence yourself

Every store sentence on a present's page links to a short extract of the store's page: the sentence marked in its place, up to
300 characters on each side, the address, the time of the fetch, the SHA-256 of the bytes and their number. Where the
page's markup keeps a label and its sentence apart, the view lists the pieces that were joined. The Sprite keeps the bytes on
its own disk for its check and serves no whole page. A sentence that isn't on show opens nothing.

To compare with the stores themselves, from any machine with `curl` and `python3`:

```sh
tools/check-evidence.sh https://gift-exit-cag74.sprites.app
```

It fetches each store's page and prints for each sentence whether it stands there now and whether it stands in the
Sprite's extract. A hash can only be compared when the store sends the same bytes to both machines.

## Asking the stores

A question on `/ask` is searched for twice in Pinecone, and a reranker puts what was found in order. One search is by meaning, in an
index with a hosted embedding model (`llama-text-embed-v2`). The other is a hybrid search in a document index (Documents API, version
2026-10): meaning and exact words (BM25) in one query, fused by rank. Each brings up to twenty store sentences. A store named in the
question limits both to that store's sentences. A reranker that Pinecone hosts (`bge-reranker-v2-m3`) reads each sentence with its store
and topic against the question and sorts them. Every hit is then looked up word for word in the saved page before it is shown
(`MergedMemory` in `gift_exit/partners.py`).

Three ways of ordering with the reranker were each run once on the same 35 questions and 74 sentences, with the expected sentences
written down before each way ran. All three put an expected sentence first on 30. Search by meaning over all stores, then the reranker, answered one
question that names a store with another store's sentence. The served way and search by meaning within the named store had no such case.

The Starter plan allows 500 rerank requests a month and the page is public, so the first 40 questions of a day (UTC) are reranked. After
those, or when a search or the reranker doesn't answer, the page shows the order of the search by meaning, without the "Order from"
line, and the journal (`journalctl -u gift-exit`) says why. A store named in the question limits this search too. When that store has no
sentence on file, the search covers all stores.

Each document holds the sentence, its store, topic, address, time of the fetch and the SHA-256 of the page. The number of sentences and
stores on the page is counted there.

## The last day

One page often gives several last days, each for different goods. The agent shows a day together with the sentence it comes
from, and that sentence has to cover the present: one that names other goods is set aside (`gift_exit/goods.py`). When the
words don't settle it, for example a day for marketplace orders, the sentence is shown with that remark and no day is taken
from it. The wake-up uses the day on show.

## The sweater

The sweater draws the same records. Every undecided present is pinned to it as a stuffed toy, or as a
parcel with a hang tag, and links to its page. A decided one leaves two loose threads and the holes. The
drawing is SVG written by code: `gift_exit/ink.py` is the brush, `garment.py` the wool, `toys.py` the presents and `sweater.py`
finds each one a place.

The sweater is on the home page. `/sweater` shows it alone.

## Two looks

`GIFT_EXIT_LOOK` picks how the pages look. `a`, the default, sets them as plain official form pages (`gift_exit/frame_a.py`,
`gift_exit/data/frame_a.css`). `plain` serves the unstyled pages the project started with, under their old name (`gift_exit/page.py`).
The records, the addresses and the forms' fields are the same in both. The typeface of `a` is Public Sans 2.001, served from
`gift_exit/data/fonts` with its license (SIL OFL 1.1) beside it.

## What each part does

| Part | Job |
| --- | --- |
| Sprite disk | One SQLite file with people, presents and every decision, plus the fetched pages, photos and paperwork |
| `sprite-env automation` | One wake-up a week before the last day, or on the day a present is due to go out. Set and deleted from inside the Sprite, with no token on it |
| Pinecone connector | Store sentences, found by hybrid search and by meaning and put in order by a hosted reranker, and people's likes, matched against a present. People are stored there as a number and what they like |
| Model on the Sprite | Gemma 4 E2B instruct on the Sprite's own processor, served by llama.cpp `b13810` on 127.0.0.1:8081 (`deploy/gift-exit-model.service`). It uses no key and no outside model service. Reads a note, names the present in a photo, and drafts the thank-you. Slowest of three runs each on 2026-12-30: 5.73 s for six notes, 6.78 s for a photo, 3.67 s for two thank-yous. Files and license: "The model's files" below |
| Model connector (Gemini) | Not granted today; once it is, it takes the place of the model on the Sprite. Reads a note, a photo of a present or its gift receipt (you check every field before it is added), and a store's pages; suggests people; drafts the thank-you |

The agent asks the gateway which connectors it has been granted and uses those. After ten minutes of sleep the first call
to a Pinecone index waited 15 s and answered 502, and the next one answered in under a second (2026-12-30, two runs). So when a
request arrives after a pause, the agent sends two small calls beside its answer, the list of indexes and one search, and sends a
502 of that kind once more. Other calls wait for these two, for 10 s at most.

Measured on 2026-12-30 after ten minutes without a request, with the model loaded: the home page's first byte came after 3.5, 3.9
and 3.7 s. A two-gift note sent 15 s after the page opened took 10.6 and 8.1 s. Sent straight to the sleeping Sprite it took 21.1 s
(28.5 and 29.6 s before the search was added to the warm-up). On a Sprite that is awake the same form took 12.5 to 16.7 s for the
note in the film, of which the model took 5 to 9 s. On the live page word patterns pick the store sentences and Pinecone ranks the people; the model on the Sprite does
neither. Without any model the forms that need one are left out, and gifts are entered in the form.

## The model's files

The weights are from [ggml-org/gemma-4-E2B-it-GGUF](https://huggingface.co/ggml-org/gemma-4-E2B-it-GGUF), made from
[google/gemma-4-E2B-it](https://huggingface.co/google/gemma-4-E2B-it), license Apache-2.0.

| File | SHA-256 |
| --- | --- |
| llama-b13810-bin-ubuntu-x64.tar.gz | `b706b790b13ab9320bcfe9e1c6ea9c7d0bd67b9f29d6859cb7fa708b3fa6438d` |
| gemma-4-E2B-it-Q4_0.gguf | `8e30dff3ac4c8434c49a7036fa15564bdbb6044e42bf04550bf1a096ad7e6a52` |
| mmproj-gemma-4-E2B-it-Q8_0.gguf | `042cc2561806cd3b5cb5efb25cab76911e3100c43cc09d854904f921924b1429` |

## Stores

29 US stores are listed in `gift_exit/data/stores.json`. The agent sends one plain request under its own name,
`gift-exit/0.1`. On 2026-12-26 a Sprite in Virginia read 24 of them. Amazon, Kohl's, Lowe's and Sephora answered 403, and
Nordstrom sent a page without its text. For those the agent says it could not read the page. For all but Lowe's it also shows
sentences copied from the page earlier that day on another machine, marked with the time.

Eleven of the 24 state where the money for a returned gift goes: Walmart, Target, Apple, Ulta, lululemon, Xbox, Best Buy,
Macy's, Nike, REI and H&M.

## Limits on the public page

Anyone can write to the live page. In one day (UTC) it takes 20 photos and papers, and it says so when they are
used up. With a model it also takes 40 notes and makes 200 calls to the model. The count and the check are one
SQL statement, so requests that arrive together can't pass the limit. Questions already answered in the last two days are answered from disk. `GIFT_EXIT_LIMIT_MODEL`
and its siblings change the numbers.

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

Grant the Pinecone connector to the Sprite's name in the Fly.io dashboard. Once the household is planted, make the document index and fill it.
The connector can create an index and can't delete one, so this is a step of its own:

```sh
python3 -m gift_exit.fill
```

For the model on the Sprite, unpack llama.cpp to `/home/sprite/gift-exit-model/llama` and put the two weights files in
`/home/sprite/gift-exit-model/weights`, then:

```sh
sudo cp deploy/gift-exit-model.service /etc/systemd/system/
sudo systemctl enable --now gift-exit-model
echo GIFT_EXIT_LOCAL=http://127.0.0.1:8081 >> /home/sprite/gift-exit/var/settings.env
echo GIFT_EXIT_MODEL=gemma-4-E2B-it >> /home/sprite/gift-exit/var/settings.env
sudo systemctl restart gift-exit
```

For a model behind a connector, grant the Gemini connector the same way as Pinecone, then name the model and restart. The agent finds the connection's ID by itself:

```sh
echo GIFT_EXIT_MODEL=the-model-name >> /home/sprite/gift-exit/var/settings.env
sudo systemctl restart gift-exit
```

The tests for the model use hand-written fixtures in `tests/fixtures`; their names say so.
