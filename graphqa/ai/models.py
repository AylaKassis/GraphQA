"""The open-weights models GraphQA knows - pinned, so a download can never be swapped or silently change.

GraphQA keeps its OWN copy of each model in the GitHub release `models-v1` of the project
(made by .github/workflows/mirror-models.yml from the official files, with their licenses). `graphqa ai pull`
downloads from that copy first and falls back to the official Hugging Face repository at the pinned revision.
Either way the file must match the sha256 below, or it is thrown away.

Both models are Apache-2.0: free to use, also commercially, and free to redistribute with the license. A licence
cannot be withdrawn from a version that is already published, so these exact files stay free to use.
"""
from __future__ import annotations

PART_SIZE = 1900 * 1024 * 1024          # GitHub release assets must be < 2 GiB: bigger files are stored in parts
MIRROR = "https://github.com/AylaKassis/GraphQA/releases/download/models-v1"

MODELS = {
    "qwen3-4b": {
        "file": "Qwen3-4B-Q4_K_M.gguf",
        "size": 2497280256,
        "sha256": "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5",
        "hf_repo": "Qwen/Qwen3-4B-GGUF",
        "hf_revision": "bc640142c66e1fdd12af0bd68f40445458f3869b",
        "license": "Apache-2.0",
        "about": "Qwen3 4B, Q4_K_M - default: the best quality / speed tested (~2.5 GB)",
    },
    "qwen2.5-1.5b": {
        "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "size": 1117320736,
        "sha256": "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
        "hf_repo": "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
        "hf_revision": "91cad51170dc346986eccefdc2dd33a9da36ead9",
        "license": "Apache-2.0",
        "about": "Qwen2.5 1.5B Instruct, Q4_K_M - for small machines, simpler suggestions (~1.1 GB)",
    },
}
DEFAULT, SMALL = "qwen3-4b", "qwen2.5-1.5b"


def parts(model: dict) -> list[str]:
    """Asset names of the model in the mirror: <file>.part1, .part2, …"""
    n = -(-model["size"] // PART_SIZE)
    return [f"{model['file']}.part{i}" for i in range(1, n + 1)]
