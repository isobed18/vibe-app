from __future__ import annotations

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


def is_near_duplicate(phash: str, existing_hashes: list[str], threshold: int = 5) -> bool:
    return any(hamming_distance(phash, existing) <= threshold for existing in existing_hashes)
