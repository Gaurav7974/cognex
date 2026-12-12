"""Fetch pinned public benchmark inputs into a user-selected directory."""

import argparse
import hashlib
import shutil
import urllib.request
from pathlib import Path
from tempfile import NamedTemporaryFile


def fetch(path, url, digest):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            with urllib.request.urlopen(url, timeout=120) as response:
                shutil.copyfileobj(response, out)
    else:
        tmp = path
    sha = hashlib.sha256()
    with tmp.open("rb") as data:
        for block in iter(lambda: data.read(1048576), b""):
            sha.update(block)
    if sha.hexdigest() != digest.lower():
        raise ValueError(f"Unexpected SHA256 for {tmp}")
    if tmp != path:
        tmp.rename(path)
    print(path.name, sha.hexdigest())


def main(root):
    fetch(root / "locomo10.json",
          "https://raw.githubusercontent.com/snap-research/locomo/main/data/locomo10.json",
          "79FA87E90F04081343B8C8DEBECB80A9A6842B76A7AA537DC9FDF651EA698FF4")
    fetch(root / "longmemeval_s_cleaned.json",
          "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json",
          "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442")
    uncased = "D241A60D5E8F04CC1B2B3E9EF7A4921B27BF526D9F6050AB90F9267A1F9E5C66"
    models = {
        "distilbert-base-cased-distilled-squad": (
            "FB134F63A53C22CE070CCAEDD3A299B57ED546E71AB391579E418E8D0BD69EE6",
            "343989712A36CD8B253EFEAF8BAF6A08B9D2583F78E395E83832E8EE9F8D8EE1"),
        "mobilebert-uncased-mnli": (
            "1DC36BC1F41B1D1DA9E8F28F69F8DC6FA316410B2CDE057756DDFB7083A48021", uncased),
        "ms-marco-MiniLM-L-6-v2": (
            "E9D8EBF845C413E981C175BFE49A3BFA9B3DCCE2A3BA54875EE5DF5A58639FBE", uncased),
    }
    for model, (weights, tokenizer) in models.items():
        url = f"https://huggingface.co/Xenova/{model}/resolve/main/"
        fetch(root / model / "tokenizer.json", url + "tokenizer.json", tokenizer)
        fetch(root / model / "model_quantized.onnx", url + "onnx/model_quantized.onnx", weights)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    main(parser.parse_args().root)
