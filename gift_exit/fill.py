"""Makes the document index and fills it with the store sentences already on file:
    python3 -m gift_exit.fill
Run it once. The Sprites connector can create an index and can't delete one, so the agent never does this by itself."""
import time

from .agent import Agent
from .gateway import GatewayError
from .partners import Memory

SCHEMA = {"fields": {"sentence": {"type": "string", "embed": {"model": "llama-text-embed-v2"},
                                  "full_text_search": {"language": "en", "stemming": False}}}}


def make(memory):
    """Creates the index unless it is there. Returns whether it had to."""
    def look():
        return memory.gateway.call("pinecone", "GET", f"indexes/{memory.documents}", headers=version)
    version = {"x-pinecone-api-version": "2026-10"}
    try:
        look()
        return False
    except GatewayError as error:
        if "answered 404" not in str(error):
            raise
    memory.gateway.call("pinecone", "POST", "indexes", {"name": memory.documents, "schema": SCHEMA, "deployment": {
        "deployment_type": "managed", "cloud": "aws", "region": "us-east-1"}}, headers=version)
    for _ in range(30):
        if look().get("status", {}).get("ready"):
            break
        time.sleep(1)
    return True


def fill(agent):
    """Copies every sentence that still stands in its saved page. Returns how many."""
    rows = []
    for hit in Memory.search(agent.memory, "stores", "gift return refund", 1000):
        page = agent.library.saved(hit["url"])
        if page and page.find(hit["sentence"]):
            rows.append({**hit, "_id": hit["id"], "fetched": page.fetched, "sha256": page.sha256})
    agent.memory.put_documents(rows)
    return len(rows)


if __name__ == "__main__":
    agent = Agent()
    print("index made" if make(agent.memory) else "index was there")
    print(fill(agent), "sentences sent")
