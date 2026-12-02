"""Token counting.

We count tokens with the real `o200k_base` byte-pair-encoding (BPE) vocabulary,
the tokenizer family used by OpenAI's gpt-oss models (the models we call on Groq).

`tiktoken` normally downloads the vocabulary file from the internet the first
time it runs. A serverless function should not depend on that, so the file is
shipped inside the project (data/o200k_base.tiktoken, 3.6 MB) and loaded here.
Each line of that file is: <token bytes in base64> <rank>.
"""

from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

import tiktoken

VOCAB_FILE = Path(__file__).resolve().parent.parent / "data" / "o200k_base.tiktoken"

# Same split regex that tiktoken uses for o200k_base (copied from tiktoken_ext).
_PAT_STR = "|".join(
    [
        r"""[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?i:'s|'t|'re|'ve|'m|'ll|'d)?""",
        r"""[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?i:'s|'t|'re|'ve|'m|'ll|'d)?""",
        r"""\p{N}{1,3}""",
        r""" ?[^\s\p{L}\p{N}]+[\r\n/]*""",
        r"""\s*[\r\n]+""",
        r"""\s+(?!\S)""",
        r"""\s+""",
    ]
)


@lru_cache(maxsize=1)
def _encoding() -> tiktoken.Encoding:
    ranks: dict[bytes, int] = {}
    with open(VOCAB_FILE, "rb") as fh:
        for line in fh:
            if line.strip():
                token_b64, rank = line.split()
                ranks[base64.b64decode(token_b64)] = int(rank)
    return tiktoken.Encoding(
        name="o200k_base",
        pat_str=_PAT_STR,
        mergeable_ranks=ranks,
        special_tokens={"<|endoftext|>": 199999, "<|endofprompt|>": 200018},
    )


def count_tokens(text: str) -> int:
    """Number of BPE tokens in `text` (special tokens are treated as plain text)."""
    return len(_encoding().encode(text, disallowed_special=()))
