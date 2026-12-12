"""Make an isolated copy with FTS-first join order. No changes to repo src."""
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1])
shutil.copytree(Path(__file__).resolve().parents[2] / "src", root,
                ignore=shutil.ignore_patterns("__pycache__"))
path = root / "cognex/store.py"
text = path.read_text(encoding="utf8")
start = text.index("sources = [", text.index("def search("))
end = text.index("constraints =", start)
query = text[start:end]
assert query.count(" JOIN ") == 3
path.write_text(text[:start] + query.replace(" JOIN ", " CROSS JOIN ") + text[end:],
                encoding="utf8")
