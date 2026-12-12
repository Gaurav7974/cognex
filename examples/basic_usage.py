"""Save a decision and look it up in a temporary SQLite database."""

from pathlib import Path
from tempfile import TemporaryDirectory

from cognex import MemoryEntry, MemoryStore


def main():
    with TemporaryDirectory() as directory:
        store = MemoryStore(Path(directory) / "example.db")
        try:
            decision = MemoryEntry(
                id="build-cache",
                project="build-tools",
                content="Use SQLite for the offline build cache.",
            )
            store.save(decision)
            for hit in store.search(query="offline", project="build-tools", limit=5):
                print(hit.id, hit.content)
        finally:
            store.close()


if __name__ == "__main__":
    main()
