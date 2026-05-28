"""VLM-based outfit scoring and suggestions.

Given a vibe prediction and an outfit image, asks a Vision-Language Model to:
1. Score how well the outfit matches the predicted vibe (0-100)
2. Identify what works and what doesn't
3. Suggest specific improvements

Default backend: local Ollama (qwen2.5vl:7b) — uses existing pipeline.vlm infra.
Also supports OpenAI/Gemini as optional remote backends.

Usage:
    from pipeline.inference.vlm_scorer import VLMScorer
    scorer = VLMScorer()  # defaults to local Ollama
    feedback = scorer.score(image, vibe="streetwear", confidence=0.85)

CLI:
    python -m pipeline.inference.vlm_scorer --image outfit.jpg --vibe streetwear
    python -m pipeline.inference.vlm_scorer --image outfit.jpg --vibe streetwear --provider openai
"""
from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image


@dataclass
class VLMFeedback:
    """Structured feedback from VLM."""
    vibe: str
    vibe_score: int  # 0-100
    summary: str
    strengths: list[str]
    weaknesses: list[str]
    suggestions: list[str]
    detected_vibe: str = ""
    raw_response: str = ""
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict:
        return {
            "vibe": self.vibe,
            "vibe_score": self.vibe_score,
            "detected_vibe": self.detected_vibe,
            "summary": self.summary,
            "strengths": self.strengths,
            "weaknesses": self.weaknesses,
            "suggestions": self.suggestions,
            "elapsed_ms": round(self.elapsed_ms, 1),
        }


# ---------------------------------------------------------------------------
# Vibe descriptions for better prompting
# ---------------------------------------------------------------------------

VIBE_DESCRIPTIONS = {
    "streetwear": "Urban street culture: oversized fits, graphic tees, sneakers, hoodies, cargo pants, bold logos, hip-hop influence",
    "gorpcore_and_techwear": "Functional outdoor/technical: hiking gear as fashion, utility pockets, waterproof fabrics, tactical aesthetics, layered performance wear",
    "high_end_classy": "Luxury & old money: tailored pieces, quality fabrics, subtle branding, business elegance, refined accessories, muted tones",
    "academia_and_preppy": "College/scholarly style: blazers, cardigans, plaid, loafers, ties, bookish aesthetic, ivy league influence",
    "clean_minimalist": "Simple & refined: neutral palette, clean lines, no patterns, scandinavian influence, quality basics, understated elegance",
    "grunge_and_biker": "Dark subculture: leather jackets, ripped denim, band tees, heavy boots, dark palette, chains, distressed textures",
    "coastal_and_resort": "Beach & vacation: linen, light colors, straw hats, sandals, flowy fabrics, tropical prints, effortless summer style",
    "soft_coquette": "Romantic & feminine: pastels, lace, ribbons, bows, ballet flats, delicate fabrics, soft girl aesthetic",
    "retro_americana": "Vintage American: western boots, denim, americana motifs, old hollywood glamour, vintage-inspired pieces",
    "boho_artistic": "Bohemian & artistic: ethnic prints, layered textiles, fringe, earthy tones, festival wear, flowing fabrics",
    "athleisure": "Sport-casual: gym-to-street, leggings, sports bras, sneakers, performance fabrics worn casually",
    "clubwear_maximalist": "Party & nightlife: sequins, bodycon, bold colors, high contrast, statement pieces, maximalist accessories",
    "modest_hijabi": "Modest fashion: full coverage, hijab styling, long sleeves, maxi lengths, layered modest looks",
    "archive_fashion": "Avant-garde & experimental: deconstructed garments, asymmetric cuts, runway-inspired, designer archive pieces",
}


def _build_ollama_prompt(vibe: str, confidence: float, top_vibes: list[dict] | None = None) -> str:
    """Build scoring prompt for a VLM.

    The target vibe is user-authored. It can be a style label, a sentence, a
    mood, or an emoji sequence, so this judges against the requested idea
    instead of assuming a fixed taxonomy class.
    """
    desc = VIBE_DESCRIPTIONS.get(vibe, vibe.replace("_", " "))

    vibe_context = ""
    if top_vibes:
        lines = [f"  - {v['vibe']}: {v['confidence']:.0%}" for v in top_vibes[:5]]
        vibe_context = (
            "\nOptional visual-model context. Do not treat this as the user request:\n"
            + "\n".join(lines)
        )

    return f"""You are a fashion vision-language judge. Look at the outfit image.

User requested vibe: {vibe}
If this is a known internal style label, its rough meaning is: {desc}
Classifier confidence for the nearest internal label: {confidence:.0%}
{vibe_context}

Return ONLY valid JSON:
{{
  "detected_vibe_phrase": "short phrase for the image's natural vibe",
  "vibe_score": <0-100 how well the outfit matches the user's requested vibe>,
  "summary": "one sentence assessment",
  "strengths": ["what works well", "..."],
  "weaknesses": ["what doesn't fit", "..."],
  "suggestions": ["specific improvement", "..."]
}}

Score guide: 90-100 perfect match, 70-89 strong, 50-69 moderate, 30-49 weak, 0-29 mismatch.
The requested vibe may be a word, phrase, sentence, mood, aesthetic, or emoji sequence.
Be specific about garments, colors, textures, accessories, silhouette, and styling. 2-4 items per list.
Do not invent garments that are not visible. Be direct and concise."""


class VLMScorer:
    """Score outfits using a Vision-Language Model. Default: local Ollama."""

    def __init__(
        self,
        provider: str = "ollama",
        model: str | None = None,
        host: str | None = None,
    ):
        self.provider = provider.lower()
        if self.provider == "ollama":
            self.model = model or os.environ.get("VLM_MODEL", "qwen2.5vl:7b")
            self.host = host or os.environ.get("OLLAMA_HOST")
        elif self.provider == "openai":
            self.model = model or "gpt-4o-mini"
            self.api_key = os.environ.get("OPENAI_API_KEY")
        elif self.provider == "gemini":
            self.model = model or "gemini-2.0-flash"
            self.api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        else:
            raise ValueError(f"Unknown VLM provider: {provider}")

    def score(
        self,
        image: Image.Image | str | Path,
        vibe: str,
        confidence: float = 1.0,
        top_vibes: list[dict] | None = None,
    ) -> VLMFeedback:
        """Score an outfit image against a vibe."""
        t0 = time.perf_counter()

        # Resolve to path for Ollama (needs file path, not PIL)
        image_path: str | None = None
        if isinstance(image, (str, Path)):
            image_path = str(Path(image).resolve())

        prompt = _build_ollama_prompt(vibe, confidence, top_vibes)

        if self.provider == "ollama":
            raw = self._call_ollama(image_path or self._save_temp(image), prompt)
        elif self.provider == "openai":
            raw = self._call_openai(image if not image_path else image_path, prompt)
        elif self.provider == "gemini":
            raw = self._call_gemini(image if not image_path else image_path, prompt)
        else:
            raise ValueError(f"Unknown provider: {self.provider}")

        elapsed = (time.perf_counter() - t0) * 1000
        return self._parse_response(raw, vibe, elapsed)

    def _save_temp(self, image: Image.Image) -> str:
        """Save PIL image to temp file for Ollama."""
        import tempfile
        tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
        image.save(tmp.name, format="JPEG", quality=85)
        return tmp.name

    def _call_ollama(self, image_path: str, prompt: str) -> str:
        """Call local Ollama VLM — uses same infra as pipeline.vlm.score_vibe."""
        import ollama

        client = ollama.Client(host=self.host) if self.host else ollama.Client()
        response = client.chat(
            model=self.model,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                    "images": [image_path],
                }
            ],
            options={"temperature": 0.1, "num_predict": 768},
        )
        return response["message"]["content"]

    def _call_openai(self, image, prompt: str) -> str:
        """Call OpenAI API (optional remote backend)."""
        import base64
        import httpx
        from io import BytesIO

        if isinstance(image, str):
            from PIL import ImageOps
            image = ImageOps.exif_transpose(Image.open(image)).convert("RGB")

        img = image.copy()
        img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=85)
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            json={
                "model": self.model,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ]}],
                "max_tokens": 800, "temperature": 0.3,
            },
            timeout=60.0,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    def _call_gemini(self, image, prompt: str) -> str:
        """Call Google Gemini API (optional remote backend)."""
        import base64
        import httpx
        from io import BytesIO

        if isinstance(image, str):
            from PIL import ImageOps
            image = ImageOps.exif_transpose(Image.open(image)).convert("RGB")

        img = image.copy()
        img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=85)
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

        resp = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            params={"key": self.api_key},
            json={
                "contents": [{"parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/jpeg", "data": b64}},
                ]}],
                "generationConfig": {"temperature": 0.3, "maxOutputTokens": 800},
            },
            timeout=60.0,
        )
        resp.raise_for_status()
        return resp.json()["candidates"][0]["content"]["parts"][0]["text"]

    @staticmethod
    def _parse_response(raw: str, vibe: str, elapsed_ms: float) -> VLMFeedback:
        """Parse JSON response from VLM."""
        from pipeline.vlm.prelabel import parse_json_response

        try:
            data = parse_json_response(raw)
        except (json.JSONDecodeError, ValueError):
            # Fallback: try regex extraction
            import re
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                try:
                    data = json.loads(match.group())
                except json.JSONDecodeError:
                    return VLMFeedback(
                        vibe=vibe, vibe_score=0,
                        summary="Failed to parse VLM response",
                        strengths=[], weaknesses=[], suggestions=[],
                        raw_response=raw, elapsed_ms=elapsed_ms,
                    )
            else:
                return VLMFeedback(
                    vibe=vibe, vibe_score=0,
                    summary="Failed to parse VLM response",
                    strengths=[], weaknesses=[], suggestions=[],
                    raw_response=raw, elapsed_ms=elapsed_ms,
                )

        return VLMFeedback(
            vibe=vibe,
            vibe_score=int(data.get("vibe_score", data.get("score", 0))),
            detected_vibe=str(data.get("detected_vibe_phrase", data.get("free_vibe", ""))),
            summary=str(data.get("summary", data.get("one_sentence", ""))),
            strengths=list(data.get("strengths", [])),
            weaknesses=list(data.get("weaknesses", [])),
            suggestions=list(data.get("suggestions", [data.get("suggestion", "")])),
            raw_response=raw,
            elapsed_ms=elapsed_ms,
        )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="VLM Outfit Scorer (default: local Ollama)")
    parser.add_argument("--image", type=str, required=True)
    parser.add_argument("--vibe", type=str, required=True)
    parser.add_argument("--confidence", type=float, default=0.85)
    parser.add_argument("--provider", default="ollama", choices=["ollama", "openai", "gemini"])
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--host", type=str, default=None, help="Ollama host URL")
    args = parser.parse_args()

    scorer = VLMScorer(provider=args.provider, model=args.model, host=args.host)
    feedback = scorer.score(args.image, args.vibe, args.confidence)

    print(json.dumps(feedback.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
