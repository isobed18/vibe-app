from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from PIL import Image


def compute_ahash(image_path: str | Path, hash_size: int = 8) -> str:
    """Compute a simple perceptual average hash without extra dependencies."""
    with Image.open(image_path) as image:
        image = image.convert("L").resize((hash_size, hash_size))
        pixels = list(image.getdata())

    average = sum(pixels) / len(pixels)
    bits = "".join("1" if pixel >= average else "0" for pixel in pixels)
    return f"{int(bits, 2):0{hash_size * hash_size // 4}x}"


def hamming_distance(hash_a: str, hash_b: str) -> int:
    return (int(hash_a, 16) ^ int(hash_b, 16)).bit_count()


class HashIndex:
    """Prefix-bucketed hash index for fast near-duplicate lookup.

    Splits each hex hash into `num_bands` prefix bands. A candidate is only
    compared against hashes sharing at least one band prefix, reducing the
    average comparison set from O(n) to O(n / 16^prefix_len) per band.
    """

    def __init__(self, hashes: list[str] | None = None, prefix_len: int = 2, num_bands: int = 2) -> None:
        self.prefix_len = prefix_len
        self.num_bands = min(num_bands, 16 // prefix_len)
        self.bands: list[dict[str, list[str]]] = [defaultdict(list) for _ in range(self.num_bands)]
        self._all: set[str] = set()
        if hashes:
            for h in hashes:
                self._insert(h)

    def _band_keys(self, h: str) -> list[str]:
        return [h[i * self.prefix_len : (i + 1) * self.prefix_len] for i in range(self.num_bands)]

    def _insert(self, h: str) -> None:
        if h in self._all:
            return
        self._all.add(h)
        for band_idx, key in enumerate(self._band_keys(h)):
            self.bands[band_idx][key].append(h)

    def add(self, h: str) -> None:
        self._insert(h)

    def is_near_duplicate(self, phash: str, threshold: int = 5) -> bool:
        candidates: set[str] = set()
        for band_idx, key in enumerate(self._band_keys(phash)):
            candidates.update(self.bands[band_idx].get(key, []))
        return any(hamming_distance(phash, c) <= threshold for c in candidates)

    def __len__(self) -> int:
        return len(self._all)


def is_near_duplicate(phash: str, existing_hashes: list[str], threshold: int = 5) -> bool:
    """Legacy linear scan — prefer HashIndex for batch operations."""
    return any(hamming_distance(phash, existing) <= threshold for existing in existing_hashes)
