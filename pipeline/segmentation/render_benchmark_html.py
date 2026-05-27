"""Render benchmark results as a detailed HTML comparison page.

Each test image gets its own section:
  - Original image
  - Per-model detection overlay (separate panels)
  - Stats table with timing, detection count, labels
  - Gender prediction

Usage:
    python -m pipeline.segmentation.render_benchmark_html
    python -m pipeline.segmentation.render_benchmark_html --results data/benchmark/benchmark_results.json
"""
from __future__ import annotations

import argparse
import base64
import json
from io import BytesIO
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw


COLORS = [
    (42, 157, 143), (231, 111, 81), (233, 196, 106), (38, 70, 83),
    (244, 162, 97), (93, 95, 239), (214, 40, 40), (46, 196, 182),
    (120, 190, 33), (180, 60, 180), (255, 140, 0), (0, 180, 220),
]


def img_to_base64(img: Image.Image, max_h: int = 700) -> str:
    if img.height > max_h:
        ratio = max_h / img.height
        img = img.resize((int(img.width * ratio), max_h), Image.LANCZOS)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode()


def draw_boxes_on_image(image: Image.Image, detections: list[dict], max_det: int = 15) -> Image.Image:
    img = image.copy()
    draw = ImageDraw.Draw(img)
    for idx, det in enumerate(detections[:max_det]):
        color = COLORS[idx % len(COLORS)]
        x1, y1, x2, y2 = det["box"]
        if x2 <= x1 or y2 <= y1:
            continue
        draw.rectangle((x1, y1, x2, y2), outline=color, width=3)
        label = f"{det['label']} {det['score']:.2f}"
        ty = max(0, y1 - 16)
        draw.rectangle((x1, ty, x1 + len(label) * 7 + 4, ty + 16), fill=color)
        draw.text((x1 + 2, ty + 1), label, fill=(255, 255, 255))
    return img


def draw_segformer_on_image(image: Image.Image, classes_found: dict) -> Image.Image:
    img = image.copy()
    draw = ImageDraw.Draw(img)
    for idx, (label, info) in enumerate(classes_found.items()):
        color = COLORS[idx % len(COLORS)]
        x1, y1, x2, y2 = info["bbox"]
        if x2 <= x1 or y2 <= y1:
            continue
        draw.rectangle((x1, y1, x2, y2), outline=color, width=3)
        text = f"{label} {info['pixel_ratio']:.0%}"
        ty = max(0, y1 - 16)
        draw.rectangle((x1, ty, x1 + len(text) * 7 + 4, ty + 16), fill=color)
        draw.text((x1 + 2, ty + 1), text, fill=(255, 255, 255))
    return img


def render_html(results: list[dict], output_path: Path) -> None:
    sections = []

    for i, entry in enumerate(results):
        vibe = entry["vibe"]
        image_path = Path(entry["image_path"])
        image_size = entry.get("image_size", [0, 0])

        try:
            original = Image.open(image_path).convert("RGB")
        except Exception:
            continue

        orig_b64 = img_to_base64(original)

        panels_html = []
        stats_rows = []

        # Detection models
        for key, label_name in [("owlv2", "OWLv2-base (current)"), ("yolos_fashionpedia", "YOLOS-Fashionpedia"), ("yolo_world", "YOLO-World-v2-S")]:
            r = entry["results"].get(key, {})
            dets = r.get("detections", [])
            overlay = draw_boxes_on_image(original, dets)
            b64 = img_to_base64(overlay)
            det_labels = [d["label"] for d in dets[:10]]
            label_list = ", ".join(det_labels)
            if len(dets) > 10:
                label_list += f" <span style='color:#888'>+{len(dets)-10} more</span>"

            panels_html.append(f"""
            <div class="panel">
                <div class="panel-title">{r.get('model', key)}</div>
                <div class="panel-subtitle">{r.get('time_sec', '?')}s &middot; ~{r.get('params_M', '?')}M params &middot; {len(dets)} detections</div>
                <img src="data:image/jpeg;base64,{b64}" />
                <div class="label-list">{label_list}</div>
            </div>
            """)

            stats_rows.append(f"<tr><td>{r.get('model', key)}</td><td>{r.get('time_sec', '?')}s</td><td>~{r.get('params_M', '?')}M</td><td>{len(dets)}</td><td>{', '.join(det_labels[:6])}</td></tr>")

        # SegFormer
        r = entry["results"].get("segformer", {})
        cls = r.get("classes_found", {})
        overlay = draw_segformer_on_image(original, cls)
        b64 = img_to_base64(overlay)
        cls_list = ", ".join(f"{k} ({v['pixel_ratio']:.0%})" for k, v in list(cls.items())[:8])

        panels_html.append(f"""
        <div class="panel">
            <div class="panel-title">{r.get('model', 'SegFormer')}</div>
            <div class="panel-subtitle">{r.get('time_sec', '?')}s &middot; ~{r.get('params_M', '?')}M params &middot; {len(cls)} classes (semantic seg)</div>
            <img src="data:image/jpeg;base64,{b64}" />
            <div class="label-list">{cls_list}</div>
        </div>
        """)

        stats_rows.append(f"<tr><td>{r.get('model', 'SegFormer')}</td><td>{r.get('time_sec', '?')}s</td><td>~{r.get('params_M', '?')}M</td><td>{len(cls)} cls</td><td>{cls_list}</td></tr>")

        # SAM2
        sam = entry["results"].get("sam2_masks", {})
        stats_rows.append(f"<tr><td>{sam.get('model', 'SAM2')}</td><td>{sam.get('time_sec', '?')}s</td><td>~{sam.get('params_M', '?')}M</td><td>{sam.get('num_masks', 0)} masks</td><td>mask generation from fastest detector</td></tr>")

        # Gender
        g = entry["results"].get("gender", {})
        gender_badge = f"<span class='badge badge-{'blue' if g.get('prediction')=='male' else 'pink'}'>{g.get('prediction', '?').upper()}</span>"
        if g.get("ambiguous"):
            gender_badge += " <span class='badge badge-gray'>AMBIGUOUS</span>"
        gender_detail = f"Male: {g.get('male_score', 0):.4f} &middot; Female: {g.get('female_score', 0):.4f} &middot; Margin: {g.get('margin', 0):.4f} &middot; {g.get('time_sec', '?')}s"

        sections.append(f"""
        <div class="sample">
            <h2>#{i+1} &mdash; <span class="vibe-tag">{vibe}</span> ({image_size[0]}x{image_size[1]})</h2>
            <div class="row">
                <div class="panel original">
                    <div class="panel-title">Original</div>
                    <div class="panel-subtitle">{image_path.name[:50]}</div>
                    <img src="data:image/jpeg;base64,{orig_b64}" />
                    <div class="gender-row">{gender_badge} {gender_detail}</div>
                </div>
                {''.join(panels_html)}
            </div>
            <table class="stats">
                <thead><tr><th>Model</th><th>Time</th><th>Params</th><th>Count</th><th>Labels Found</th></tr></thead>
                <tbody>{''.join(stats_rows)}</tbody>
            </table>
        </div>
        """)

    # Averages
    avg_html = "<h2>Averages Across All Samples</h2><table class='stats'><thead><tr><th>Model</th><th>Avg Time</th><th>Params</th><th>Avg Count</th><th>Speedup vs OWLv2</th></tr></thead><tbody>"
    owl_avg = 0
    for key, label in [("owlv2", "OWLv2-base"), ("yolos_fashionpedia", "YOLOS-Fashionpedia"), ("yolo_world", "YOLO-World-v2-S"), ("segformer", "SegFormer-B2-Clothes"), ("sam2_masks", "SAM2.1-tiny"), ("gender", "CLIP Gender")]:
        times = [e["results"][key]["time_sec"] for e in results if key in e["results"]]
        if not times:
            continue
        avg_t = sum(times) / len(times)
        if key == "owlv2":
            owl_avg = avg_t
        params = results[0]["results"].get(key, {}).get("params_M", "?")
        if key in ["owlv2", "yolos_fashionpedia", "yolo_world"]:
            counts = [len(e["results"][key].get("detections", [])) for e in results]
            avg_c = sum(counts) / len(counts)
            speedup = f"{owl_avg/avg_t:.1f}x" if avg_t > 0 else "-"
            highlight = ' style="background:#d4edda;font-weight:bold"' if key == "yolo_world" else ""
            avg_html += f'<tr{highlight}><td>{label}</td><td>{avg_t:.3f}s</td><td>~{params}M</td><td>{avg_c:.1f} det</td><td>{speedup}</td></tr>'
        elif key == "segformer":
            counts = [len(e["results"][key].get("classes_found", {})) for e in results]
            avg_c = sum(counts) / len(counts)
            speedup = f"{owl_avg/avg_t:.1f}x" if avg_t > 0 else "-"
            avg_html += f'<tr><td>{label}</td><td>{avg_t:.3f}s</td><td>~{params}M</td><td>{avg_c:.1f} cls</td><td>{speedup}</td></tr>'
        else:
            avg_html += f'<tr><td>{label}</td><td>{avg_t:.3f}s</td><td>~{params}M</td><td>-</td><td>-</td></tr>'
    avg_html += "</tbody></table>"

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Vibe AI - Detector Benchmark</title>
<style>
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #1a1a2e; color: #eee; margin: 0; padding: 20px; }}
h1 {{ text-align: center; color: #e94560; margin-bottom: 5px; }}
h2 {{ color: #0f3460; background: #e94560; padding: 10px 16px; border-radius: 8px; margin: 30px 0 15px; }}
.vibe-tag {{ background: #0f3460; padding: 2px 10px; border-radius: 12px; font-size: 0.85em; }}
.subtitle {{ text-align: center; color: #888; margin-bottom: 30px; }}
.row {{ display: flex; gap: 10px; overflow-x: auto; padding-bottom: 10px; align-items: flex-start; }}
.panel {{ background: #16213e; border-radius: 10px; padding: 10px; min-width: 280px; max-width: 380px; flex-shrink: 0; }}
.panel.original {{ border: 2px solid #e94560; }}
.panel img {{ width: 100%; border-radius: 6px; }}
.panel-title {{ font-weight: bold; font-size: 1.05em; color: #e94560; margin-bottom: 2px; }}
.panel-subtitle {{ font-size: 0.8em; color: #888; margin-bottom: 6px; }}
.label-list {{ font-size: 0.78em; color: #aaa; margin-top: 6px; line-height: 1.4; }}
.gender-row {{ margin-top: 8px; font-size: 0.85em; }}
.badge {{ padding: 2px 8px; border-radius: 10px; font-weight: bold; font-size: 0.85em; }}
.badge-blue {{ background: #2196f3; color: white; }}
.badge-pink {{ background: #e91e8a; color: white; }}
.badge-gray {{ background: #666; color: white; }}
.stats {{ width: 100%; border-collapse: collapse; margin: 15px 0 30px; background: #16213e; border-radius: 8px; overflow: hidden; }}
.stats th {{ background: #0f3460; padding: 8px 12px; text-align: left; font-size: 0.85em; }}
.stats td {{ padding: 6px 12px; border-bottom: 1px solid #1a1a3e; font-size: 0.82em; }}
.stats tr:hover {{ background: #1a1a4e; }}
.sample {{ margin-bottom: 40px; }}
</style></head><body>
<h1>Vibe AI &mdash; Detector Benchmark</h1>
<p class="subtitle">{len(results)} samples &middot; CPU inference &middot; OWLv2 vs YOLOS-Fashionpedia vs YOLO-World vs SegFormer + Gender CLIP</p>
{avg_html}
{''.join(sections)}
</body></html>"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    print(f"Report saved: {output_path}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=Path("data/benchmark/benchmark_results.json"))
    parser.add_argument("--output", type=Path, default=Path("data/benchmark/benchmark_report.html"))
    args = parser.parse_args()

    results = json.loads(args.results.read_text(encoding="utf-8"))
    render_html(results, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
