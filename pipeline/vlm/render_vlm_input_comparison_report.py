from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

from pipeline.vlm.segmentation_item_preview import build_prompt


MODE_LABELS = {
    "crop_sheet": "Prompt type: full image + numbered crop sheet",
    "boxed_full": "Prompt type: numbered full image only",
    "full_boxed_crop_sheet": "Prompt type: full image + numbered full image + numbered crop sheet",
}


MODE_HELPERS = {
    "crop_sheet": ["crop_sheet"],
    "boxed_full": ["numbered_boxes"],
    "full_boxed_crop_sheet": ["numbered_boxes", "crop_sheet"],
}


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def rel(path: Path, base: Path) -> str:
    return path.resolve().relative_to(base.resolve()).as_posix()


def image_tag(path: Path, base: Path, label: str) -> str:
    if not path.exists():
        return f"<div class='missing'>missing image: {html.escape(str(path))}</div>"
    return (
        "<figure>"
        f"<figcaption>{html.escape(label)}</figcaption>"
        f"<img src='{html.escape(rel(path, base))}' alt='{html.escape(label)}'>"
        "</figure>"
    )


def images_sent_for_mode(mode: str, result: dict, root: Path) -> list[Path]:
    images = []
    if mode in {"full", "crop_sheet", "full_crop_sheet", "full_boxed_crop_sheet"}:
        images.append(root / result["image_path"])
    if mode in {"boxed_full", "full_boxed_crop_sheet"}:
        images.append(root / result["numbered_boxes"])
    if mode in {"crop_sheet", "full_crop_sheet", "full_boxed_crop_sheet"}:
        images.append(root / result["crop_sheet"])
    return images


def prompt_details(mode: str, result: dict, root: Path) -> str:
    segmentation = read_json(root / result["segmentation_json"])
    prompt = build_prompt(segmentation)
    images = images_sent_for_mode(mode, result, root)
    image_lines = "\n".join(str(path) for path in images)
    return (
        "<details open class='prompt-full'>"
        "<summary>Exact VLM prompt and image inputs</summary>"
        "<h4>Images sent</h4>"
        f"<pre>{html.escape(image_lines)}</pre>"
        "<h4>Prompt text</h4>"
        f"<pre>{html.escape(prompt)}</pre>"
        "</details>"
    )


def item_table(vlm_payload: dict) -> str:
    rows = []
    for item in vlm_payload.get("items", []):
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(item.get('id', '')))}</td>"
            f"<td>{html.escape(str(item.get('visible', '')))}</td>"
            f"<td>{html.escape(item.get('detector_label') or '')}</td>"
            f"<td>{html.escape(item.get('vlm_label') or '')}</td>"
            f"<td>{html.escape(item.get('category') or '')}</td>"
            f"<td>{html.escape(item.get('description') or '')}</td>"
            "</tr>"
        )
    return (
        "<table>"
        "<thead><tr><th>id</th><th>visible</th><th>detector</th><th>vlm label</th><th>category</th><th>description</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table>"
    )


def missing_items(vlm_payload: dict) -> str:
    missing = vlm_payload.get("missing_visible_items") or []
    if not missing:
        return ""
    rows = []
    for item in missing:
        rows.append(
            "<li>"
            f"<strong>{html.escape(item.get('label') or 'item')}</strong>: "
            f"{html.escape(item.get('description') or '')}"
            "</li>"
        )
    return f"<div class='warning'><h4>Missing visible items</h4><ul>{''.join(rows)}</ul></div>"


def mode_block(mode: str, result: dict, root: Path, report_dir: Path) -> str:
    mode_paths = result["modes"][mode]
    vlm_path = root / mode_paths["json_path"]
    preview_path = root / mode_paths["preview_path"]
    vlm_payload = read_json(vlm_path)
    helper_images = []
    for helper_key in MODE_HELPERS[mode]:
        helper_images.append(image_tag(root / result[helper_key], report_dir, helper_key.replace("_", " ")))
    prompt_images = ", ".join(helper_key.replace("_", " ") for helper_key in MODE_HELPERS[mode])
    prompt_card = (
        "<div class='prompt'>"
        f"<h4>{html.escape(MODE_LABELS[mode])}</h4>"
        f"<p><strong>Images sent to VLM:</strong> {html.escape(prompt_images)}</p>"
        "<p><strong>Instruction summary:</strong> For each segmentation id, describe only what is visible in that region. "
        "Use numbered box location for context and numbered crop detail when available. Return one JSON item per detection id. "
        "Do not score confidence, do not invent hidden items, and list visible fashion items missed by segmentation separately.</p>"
        "</div>"
    )
    meta = (
        "<div class='meta'>"
        f"<span>image_type: {html.escape(str(vlm_payload.get('image_type', '')))}</span>"
        f"<span>gender: {html.escape(str(vlm_payload.get('gender_presentation', '')))}</span>"
        f"<span>style: {html.escape(str(vlm_payload.get('overall_style_phrase', '')))}</span>"
        "</div>"
    )
    return (
        f"<section class='mode' id='{html.escape(mode)}'>"
        f"<h3>{html.escape(mode)}</h3>"
        f"{prompt_card}"
        f"{prompt_details(mode, result, root)}"
        f"{meta}"
        "<div class='images'>"
        f"{''.join(helper_images)}"
        f"{image_tag(preview_path, report_dir, 'VLM overlay preview')}"
        "</div>"
        f"{item_table(vlm_payload)}"
        f"{missing_items(vlm_payload)}"
        "<details><summary>Full JSON</summary>"
        f"<pre>{html.escape(json.dumps(vlm_payload, ensure_ascii=False, indent=2))}</pre>"
        "</details>"
        "</section>"
    )


def render_report(summary_path: Path, output_path: Path) -> None:
    root = Path.cwd()
    summary = read_json(summary_path)
    report_dir = output_path.parent
    sections = []
    for index, result in enumerate(summary.get("results", []), start=1):
        if "error" in result:
            sections.append(
                f"<section class='example'><h2>Example {index}: error</h2><pre>{html.escape(result['error'])}</pre></section>"
            )
            continue
        image_name = Path(result["image_path"]).name
        helpers = (
            "<div class='images compact'>"
            f"{image_tag(root / result['numbered_boxes'], report_dir, 'numbered full image')}"
            f"{image_tag(root / result['crop_sheet'], report_dir, 'numbered crop sheet')}"
            "</div>"
        )
        modes = "\n".join(mode_block(mode, result, root, report_dir) for mode in result["modes"])
        sections.append(
            "<section class='example'>"
            f"<h2>Example {index}: {html.escape(result['vibe'])} / {html.escape(image_name)}</h2>"
            f"{helpers}"
            f"{modes}"
            "</section>"
        )

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>VLM Input Comparison Report</title>
  <style>
    body {{
      margin: 0;
      font-family: Arial, Helvetica, sans-serif;
      color: #1f2328;
      background: #f6f5f1;
      line-height: 1.45;
    }}
    header {{
      position: sticky;
      top: 0;
      z-index: 5;
      background: #242424;
      color: white;
      padding: 14px 22px;
    }}
    h1, h2, h3, h4 {{
      margin: 0;
    }}
    h2 {{
      margin: 22px 0 14px;
      padding-bottom: 8px;
      border-bottom: 2px solid #d8d5cc;
    }}
    h3 {{
      margin-bottom: 12px;
    }}
    .example {{
      padding: 0 22px 28px;
      border-bottom: 4px solid #dedbd2;
    }}
    .mode {{
      background: white;
      border: 1px solid #d9d9d9;
      border-radius: 6px;
      padding: 16px;
      margin: 18px 0;
    }}
    .prompt {{
      background: #f1f4f8;
      border-left: 4px solid #4267b2;
      padding: 12px;
      margin-bottom: 12px;
    }}
    .prompt p {{
      margin: 8px 0 0;
    }}
    .meta {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin: 10px 0 14px;
    }}
    .meta span {{
      background: #eee9df;
      border-radius: 4px;
      padding: 4px 8px;
      font-size: 13px;
    }}
    .images {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
      gap: 14px;
      align-items: start;
      margin-bottom: 14px;
    }}
    .images.compact {{
      grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
    }}
    figure {{
      margin: 0;
      background: #fafafa;
      border: 1px solid #ddd;
      border-radius: 5px;
      padding: 8px;
    }}
    figcaption {{
      font-weight: 700;
      margin-bottom: 8px;
      font-size: 14px;
    }}
    img {{
      display: block;
      width: 100%;
      max-height: 760px;
      object-fit: contain;
      background: #eee;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 12px 0;
      table-layout: fixed;
      font-size: 14px;
    }}
    th, td {{
      border: 1px solid #ddd;
      padding: 8px;
      vertical-align: top;
      word-wrap: break-word;
    }}
    th {{
      background: #2e2e2e;
      color: white;
      text-align: left;
    }}
    th:nth-child(1), td:nth-child(1) {{ width: 42px; }}
    th:nth-child(2), td:nth-child(2) {{ width: 68px; }}
    th:nth-child(3), td:nth-child(3) {{ width: 120px; }}
    th:nth-child(4), td:nth-child(4) {{ width: 150px; }}
    th:nth-child(5), td:nth-child(5) {{ width: 100px; }}
    .warning {{
      background: #fff4e5;
      border-left: 4px solid #d9822b;
      padding: 10px 12px;
      margin: 12px 0;
    }}
    pre {{
      white-space: pre-wrap;
      background: #171717;
      color: #f0f0f0;
      padding: 12px;
      border-radius: 5px;
      overflow-x: auto;
    }}
    .prompt-full {{
      margin: 12px 0;
      border: 1px solid #d0d7de;
      border-radius: 5px;
      padding: 10px;
      background: #fbfbfb;
    }}
    .prompt-full pre {{
      max-height: 360px;
    }}
    summary {{
      cursor: pointer;
      font-weight: 700;
      margin-top: 10px;
    }}
    .missing {{
      color: #9b1c1c;
      background: #ffecec;
      padding: 10px;
    }}
  </style>
</head>
<body>
  <header>
    <h1>VLM Input Comparison Report</h1>
  </header>
  {''.join(sections)}
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html_doc, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a readable HTML report for VLM input mode comparisons.")
    parser.add_argument(
        "--summary",
        type=Path,
        default=Path("data/vlm_input_comparison/comparison_summary.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/vlm_input_comparison/comparison_report.html"),
    )
    args = parser.parse_args()
    render_report(args.summary, args.output)
    print(args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
