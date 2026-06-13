from __future__ import annotations

import html
import json
import math
import random
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from pptx import Presentation
from pptx.dml.color import RGBColor as PptRGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches as PptInches
from pptx.util import Pt as PptPt
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image as PdfImage,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "final"
ASSETS = OUT / "assets"
QA = OUT / "qa"
OUT.mkdir(parents=True, exist_ok=True)
ASSETS.mkdir(parents=True, exist_ok=True)
QA.mkdir(parents=True, exist_ok=True)


COURSE = "CENG-442 Microservice Architecture"
PROJECT = "Vibe: Social Fashion Leagues"
SUBTITLE = "Microservice-based social fashion competition with wardrobe intelligence"
TEAM = "Ishak Bedir Yorganci - 23118080033; Yusuf Duman - 22118080056"
INSTRUCTOR = "Asst. Prof. Dr. Huseyin Temucin"
TERM = "Spring 2026"


BG = (248, 244, 240)
SURFACE = (250, 246, 240)
SURFACE_2 = (242, 237, 230)
TEXT = (44, 44, 44)
MUTED = (105, 105, 105)
TERRACOTTA = (226, 122, 95)
CORAL = (255, 138, 101)
SAGE = (168, 181, 162)
ROSE = (216, 167, 181)
GOLD = (232, 195, 158)
DARK = (28, 25, 23)
GREEN = (76, 132, 89)
RED = (204, 92, 78)
BLUE = (90, 119, 160)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def wrap_text(text: str, width: int) -> str:
    return "\n".join(textwrap.wrap(text, width=width, break_long_words=False))


def rounded(draw: ImageDraw.ImageDraw, box, radius: int, fill, outline=None, width: int = 2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def arrow(draw: ImageDraw.ImageDraw, start, end, color=(92, 92, 92), width=4):
    draw.line([start, end], fill=color, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    length = 14
    for delta in (math.pi * 0.82, -math.pi * 0.82):
        x = end[0] + length * math.cos(angle + delta)
        y = end[1] + length * math.sin(angle + delta)
        draw.line([end, (x, y)], fill=color, width=width)


def write_center(draw, box, text, fnt, fill=TEXT, spacing=4):
    lines = text.split("\n")
    heights = [draw.textbbox((0, 0), line, font=fnt)[3] for line in lines]
    total = sum(heights) + spacing * (len(lines) - 1)
    y = box[1] + (box[3] - box[1] - total) / 2
    for line, h in zip(lines, heights):
        bbox = draw.textbbox((0, 0), line, font=fnt)
        x = box[0] + (box[2] - box[0] - (bbox[2] - bbox[0])) / 2
        draw.text((x, y), line, font=fnt, fill=fill)
        y += h + spacing


def save_canvas(name: str, size=(1600, 900)) -> tuple[Image.Image, ImageDraw.ImageDraw, Path]:
    img = Image.new("RGB", size, BG)
    draw = ImageDraw.Draw(img)
    path = ASSETS / name
    return img, draw, path


def card(draw, box, title, body=None, accent=TERRACOTTA, title_size=28, body_size=21):
    rounded(draw, box, 22, SURFACE, outline=(220, 210, 200), width=2)
    draw.rounded_rectangle((box[0], box[1], box[0] + 12, box[3]), radius=8, fill=accent)
    draw.text((box[0] + 28, box[1] + 22), title, font=font(title_size, True), fill=TEXT)
    if body:
        draw.text((box[0] + 28, box[1] + 62), wrap_text(body, 38), font=font(body_size), fill=MUTED, spacing=6)


def make_architecture_map() -> Path:
    img, draw, path = save_canvas("architecture_map.png")
    draw.text((70, 55), "Final System Architecture", font=font(46, True), fill=TEXT)
    draw.text((72, 112), "4 business microservices behind one gateway, with supporting infrastructure", font=font(24), fill=MUTED)

    mobile = (575, 155, 1025, 250)
    gateway = (575, 335, 1025, 430)
    rounded(draw, mobile, 24, (255, 255, 255), outline=TERRACOTTA, width=4)
    write_center(draw, mobile, "React Native / Expo\nMobile App", font(27, True))
    rounded(draw, gateway, 24, (255, 238, 231), outline=TERRACOTTA, width=4)
    write_center(draw, gateway, "Nginx API Gateway\npublic entry point", font(27, True))
    arrow(draw, (800, 250), (800, 335), TERRACOTTA, 5)

    services = [
        ("User Service", "auth, profiles, follows\nXP, rank, wardrobe", (80, 555, 385, 705), SAGE),
        ("Content Service", "posts, media, vibes\nratings, feed", (455, 555, 760, 705), GOLD),
        ("League Service", "leagues, seasons\nmatchups, battles", (835, 555, 1140, 705), BLUE),
        ("AI Service", "swipe learning\nwardrobe scoring", (1215, 555, 1520, 705), ROSE),
    ]
    for title, body, box, accent in services:
        rounded(draw, box, 22, (255, 255, 255), outline=accent, width=4)
        draw.text((box[0] + 30, box[1] + 30), title, font=font(26, True), fill=TEXT)
        draw.text((box[0] + 30, box[1] + 72), body, font=font(20), fill=MUTED, spacing=5)
        arrow(draw, (800, 430), ((box[0] + box[2]) // 2, box[1]), (96, 96, 96), 4)

    infra = [
        ("MinIO", "wardrobe media", (135, 790, 340, 855)),
        ("Redis", "AI cache", (500, 790, 705, 855)),
        ("Prometheus + Grafana", "metrics", (855, 790, 1110, 855)),
        ("Host ML Helper", "OT + VLM + Polyvore", (1240, 790, 1495, 855)),
    ]
    for title, body, box in infra:
        rounded(draw, box, 18, (246, 241, 234), outline=(225, 195, 160), width=3)
        write_center(draw, box, f"{title}\n{body}", font(18, True), fill=TEXT)
    arrow(draw, (1365, 705), (1365, 790), TERRACOTTA, 4)
    arrow(draw, (1320, 790), (1110, 822), (96, 96, 96), 3)
    img.save(path)
    return path


def make_product_loop() -> Path:
    img, draw, path = save_canvas("product_loop.png")
    draw.text((70, 55), "Product Loop", font=font(46, True), fill=TEXT)
    draw.text((72, 112), "The implemented app connects posting, feedback, competition, and wardrobe intelligence", font=font(24), fill=MUTED)
    steps = [
        ("1", "Upload outfit", "video or wardrobe item", TERRACOTTA),
        ("2", "Community feedback", "likes, comments, stars", GOLD),
        ("3", "League battle", "matchups by vibe", BLUE),
        ("4", "Progression", "XP, RP, ranks, streaks", SAGE),
        ("5", "AI styling", "score, complete, recommend", ROSE),
    ]
    centers = [(190, 450), (500, 450), (810, 450), (1120, 450), (1430, 450)]
    for idx, (num, title, sub, color) in enumerate(steps):
        x, y = centers[idx]
        draw.ellipse((x - 82, y - 82, x + 82, y + 82), fill=(255, 255, 255), outline=color, width=6)
        draw.text((x - 18, y - 56), num, font=font(44, True), fill=color)
        box = (x - 125, y + 110, x + 125, y + 205)
        rounded(draw, box, 18, SURFACE, outline=(220, 210, 200), width=2)
        write_center(draw, box, f"{title}\n{sub}", font(20, True), fill=TEXT)
        if idx < len(steps) - 1:
            arrow(draw, (x + 93, y), (centers[idx + 1][0] - 93, y), (120, 120, 120), 5)
    draw.arc((145, 270, 1475, 760), start=18, end=342, fill=(190, 180, 168), width=3)
    arrow(draw, (250, 710), (180, 535), (190, 180, 168), 4)
    img.save(path)
    return path


def make_service_grid() -> Path:
    img, draw, path = save_canvas("service_grid.png")
    draw.text((70, 55), "Microservice Decomposition", font=font(46, True), fill=TEXT)
    draw.text((72, 112), "Each service owns a separate business capability and database", font=font(24), fill=MUTED)
    services = [
        ("User Service", "Identity and social state", ["Register/login", "Profiles and follows", "Notifications", "XP, ranks, MMR", "Wardrobe ownership"], SAGE),
        ("Content Service", "Social content and feed", ["Outfit posts", "Media upload", "Vibes", "Ratings", "Likes and comments"], GOLD),
        ("League Service", "Competition domain", ["Leagues", "Seasons", "Ranked queue", "Matchups", "Battle resolution"], BLUE),
        ("AI Service", "Style intelligence", ["Swipe learning", "Style profile", "Outfit score", "Fill slot", "Polyvore retrieval"], ROSE),
    ]
    for i, (title, subtitle, bullets, accent) in enumerate(services):
        x = 85 + i * 380
        box = (x, 210, x + 325, 765)
        rounded(draw, box, 24, (255, 255, 255), outline=accent, width=4)
        draw.rounded_rectangle((x + 26, 240, x + 86, 300), radius=18, fill=accent)
        write_center(draw, (x + 26, 240, x + 86, 300), str(i + 1), font(28, True), fill=(255, 255, 255))
        draw.text((x + 105, 236), title, font=font(25, True), fill=TEXT)
        draw.text((x + 105, 270), subtitle, font=font(18), fill=MUTED)
        y = 355
        for b in bullets:
            draw.ellipse((x + 35, y + 8, x + 49, y + 22), fill=accent)
            draw.text((x + 63, y), b, font=font(20), fill=TEXT)
            y += 58
        draw.line((x + 35, 685, x + 290, 685), fill=(225, 218, 210), width=2)
        draw.text((x + 35, 707), "Own DB + public/internal APIs", font=font(17, True), fill=MUTED)
    img.save(path)
    return path


def make_battle_flow() -> Path:
    img, draw, path = save_canvas("battle_flow.png")
    draw.text((70, 55), "League and Battle Workflow", font=font(46, True), fill=TEXT)
    lanes = [
        ("Mobile App", 170, TERRACOTTA),
        ("Content Service", 445, GOLD),
        ("League Service", 720, BLUE),
        ("User Service", 995, SAGE),
        ("WebSocket", 1270, ROSE),
    ]
    for name, x, color in lanes:
        draw.text((x - 70, 140), name, font=font(22, True), fill=TEXT)
        draw.line((x, 185, x, 820), fill=(220, 214, 207), width=3)
        draw.ellipse((x - 8, 177, x + 8, 193), fill=color)
    events = [
        (170, 445, 245, "Create post with vibe/league"),
        (445, 995, 330, "Award post XP"),
        (445, 720, 415, "Attach post to matchup"),
        (720, 445, 500, "Fetch post ratings"),
        (720, 995, 585, "Award battle XP/RP"),
        (720, 1270, 670, "Broadcast standings"),
    ]
    for a, b, y, label in events:
        arrow(draw, (a + 8, y), (b - 8 if b > a else b + 8, y), (100, 100, 100), 4)
        mid = min(a, b) + abs(a - b) / 2
        draw.text((mid - 135, y - 35), label, font=font(18, True), fill=TEXT)
    call = (145, 745, 1460, 835)
    rounded(draw, call, 18, (255, 250, 245), outline=TERRACOTTA, width=2)
    draw.text((175, 770), "Design point: the post remains owned by Content Service; League Service only stores post IDs needed for matchup state.", font=font(22, True), fill=TEXT)
    img.save(path)
    return path


def make_wardrobe_ai_flow() -> Path:
    img, draw, path = save_canvas("wardrobe_ai_flow.png")
    draw.text((70, 55), "Wardrobe AI Pipeline", font=font(46, True), fill=TEXT)
    draw.text((72, 112), "Original media is stored for the user interface; processed media and embeddings support recommendations", font=font(24), fill=MUTED)
    nodes = [
        ("Upload item", "original image", (70, 295, 310, 430), TERRACOTTA),
        ("User Service", "item record + owner", (395, 295, 635, 430), SAGE),
        ("MinIO", "original media object", (395, 540, 635, 675), GOLD),
        ("AI Service", "metadata callback", (720, 295, 960, 430), ROSE),
        ("Host ML Helper", "FashionCLIP + VLM + OT", (1045, 295, 1285, 430), BLUE),
        ("Recommendation", "score, complete, catalog", (1320, 540, 1560, 675), TERRACOTTA),
    ]
    for title, body, box, accent in nodes:
        rounded(draw, box, 22, (255, 255, 255), outline=accent, width=4)
        write_center(draw, (box[0], box[1] + 10, box[2], box[1] + 62), title, font(24, True), fill=TEXT)
        write_center(draw, (box[0] + 15, box[1] + 65, box[2] - 15, box[3] - 15), body, font(19), fill=MUTED)
    arrow(draw, (310, 362), (395, 362), TERRACOTTA, 5)
    arrow(draw, (515, 430), (515, 540), GOLD, 5)
    arrow(draw, (635, 362), (720, 362), (110, 110, 110), 5)
    arrow(draw, (960, 362), (1045, 362), (110, 110, 110), 5)
    arrow(draw, (1165, 430), (1440, 540), (110, 110, 110), 5)
    labels = [
        ("Category", (745, 510), ROSE),
        ("Name", (900, 510), ROSE),
        ("Style tags", (1040, 510), ROSE),
        ("Colors", (1230, 510), ROSE),
        ("Embedding", (1370, 510), ROSE),
    ]
    for text, pos, color in labels:
        rounded(draw, (pos[0], pos[1], pos[0] + 130, pos[1] + 48), 18, (255, 242, 246), outline=color, width=2)
        write_center(draw, (pos[0], pos[1], pos[0] + 130, pos[1] + 48), text, font(16, True), fill=TEXT)
    draw.text((90, 785), "Runtime rule: recommendations should report the real model backend when Outfit Transformer is used; heuristic fallback is only a degraded path.", font=font(22, True), fill=TEXT)
    img.save(path)
    return path


def image_quality_score(path: Path) -> float:
    try:
        im = Image.open(path).convert("RGB").resize((64, 64))
    except Exception:
        return -1.0
    pixels = list(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())
    avg = tuple(sum(p[i] for p in pixels) / len(pixels) for i in range(3))
    variance = sum(sum((p[i] - avg[i]) ** 2 for i in range(3)) for p in pixels) / len(pixels)
    white_ratio = sum(1 for p in pixels if min(p) > 238) / len(pixels)
    return variance * (1 - white_ratio * 0.7)


def find_polyvore_samples(limit=12) -> list[Path]:
    roots = [
        Path("C:/Users/Yusuf/Desktop/projects/WardrobeAware/data/polyvore_outfits/images"),
        ROOT / "data" / "polyvore_outfits" / "images",
    ]
    candidates: list[Path] = []
    for root in roots:
        if root.exists():
            candidates.extend(p for p in root.glob("*.jpg") if p.is_file())
            candidates.extend(p for p in root.glob("*.png") if p.is_file())
            break
    if not candidates:
        return []
    random.seed(442)
    pool = random.sample(candidates, min(450, len(candidates)))
    ranked = sorted(pool, key=image_quality_score, reverse=True)
    return ranked[:limit]


def load_polyvore_metadata() -> dict:
    path = Path("C:/Users/Yusuf/Desktop/projects/WardrobeAware/data/polyvore_outfits/polyvore_item_metadata.json")
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def make_polyvore_board() -> Path:
    img, draw, path = save_canvas("polyvore_catalog_board.png")
    draw.text((70, 55), "Polyvore-style Catalog Evidence", font=font(46, True), fill=TEXT)
    draw.text((72, 112), "Curated outfit datasets give the AI service a visual basis for compatibility and fill-in-the-blank retrieval", font=font(24), fill=MUTED)
    samples = find_polyvore_samples(12)
    metadata = load_polyvore_metadata()
    start_x, start_y = 95, 190
    cell_w, cell_h = 220, 205
    for i in range(12):
        row = i // 6
        col = i % 6
        x = start_x + col * 245
        y = start_y + row * 265
        rounded(draw, (x, y, x + cell_w, y + cell_h), 20, (255, 255, 255), outline=(222, 214, 205), width=2)
        if i < len(samples):
            try:
                sample = Image.open(samples[i]).convert("RGB")
                sample = ImageOps.contain(sample, (cell_w - 34, cell_h - 58), Image.Resampling.LANCZOS)
                bg = Image.new("RGB", (cell_w - 34, cell_h - 58), (255, 255, 255))
                bg.paste(sample, ((bg.width - sample.width) // 2, (bg.height - sample.height) // 2))
                img.paste(bg, (x + 17, y + 16))
            except Exception:
                draw.rectangle((x + 30, y + 25, x + cell_w - 30, y + cell_h - 65), fill=(235, 230, 224))
        else:
            draw.rectangle((x + 30, y + 25, x + cell_w - 30, y + cell_h - 65), fill=(235, 230, 224))
        draw.line((x + 20, y + cell_h - 44, x + cell_w - 20, y + cell_h - 44), fill=(232, 225, 218), width=2)
        label = "catalog item"
        if i < len(samples):
            raw = metadata.get(samples[i].stem) or {}
            label = str(raw.get("semantic_category") or raw.get("category") or "catalog item").replace("_", " ")
            if len(label) > 18:
                label = label[:17].rstrip() + "."
        draw.text((x + 22, y + cell_h - 34), label, font=font(17, True), fill=MUTED)
    note = (95, 760, 1505, 845)
    rounded(draw, note, 18, (255, 250, 245), outline=TERRACOTTA, width=2)
    draw.text((125, 785), "In Vibe, Polyvore is not a UI feature by itself; it is used as catalog evidence for complementary item retrieval and recommendation ranking.", font=font(22, True), fill=TEXT)
    img.save(path)
    return path


def make_data_ownership() -> Path:
    img, draw, path = save_canvas("data_ownership.png")
    draw.text((70, 55), "Data Ownership and Storage Boundaries", font=font(46, True), fill=TEXT)
    rows = [
        ("User", "users, follows, notifications, XP, rank, wardrobe records", SAGE),
        ("Content", "posts, media metadata, vibes, ratings, likes, comments, feed", GOLD),
        ("League", "leagues, seasons, memberships, matchups, ranked queue", BLUE),
        ("AI", "swipe actions, style signals, recommendation metadata", ROSE),
        ("Infra", "MinIO objects, Redis cache, metrics volumes", TERRACOTTA),
    ]
    y = 180
    for name, owned, color in rows:
        rounded(draw, (120, y, 380, y + 95), 20, (255, 255, 255), outline=color, width=4)
        write_center(draw, (120, y, 380, y + 95), name, font(26, True), fill=TEXT)
        rounded(draw, (430, y, 1210, y + 95), 20, SURFACE, outline=(220, 210, 200), width=2)
        draw.text((460, y + 28), owned, font=font(22), fill=TEXT)
        rounded(draw, (1260, y, 1480, y + 95), 20, (255, 250, 245), outline=(220, 210, 200), width=2)
        write_center(draw, (1260, y, 1480, y + 95), "API only\nno DB sharing", font(18, True), fill=MUTED)
        y += 125
    img.save(path)
    return path


def make_observability_security() -> Path:
    img, draw, path = save_canvas("observability_security.png")
    draw.text((70, 55), "Reliability, Security, and Scaling", font=font(46, True), fill=TEXT)
    tiles = [
        ("Gateway hardening", "rate limits\nsecurity headers\ninternal route blocking", TERRACOTTA),
        ("Request traceability", "X-Request-ID\nstructured logs\nservice health", GOLD),
        ("Metrics", "Prometheus\nroute-template labels\nGrafana dashboards", SAGE),
        ("AI scale-out", "stateless API\nRedis cache\nDocker DNS routing", BLUE),
        ("Graceful fallback", "best-effort calls\ncircuit breakers\nnon-critical failures logged", ROSE),
        ("Storage isolation", "separate DBs\nMinIO media\nvolumes per service", (150, 135, 112)),
    ]
    for i, (title, body, color) in enumerate(tiles):
        x = 95 + (i % 3) * 500
        y = 195 + (i // 3) * 295
        rounded(draw, (x, y, x + 410, y + 210), 24, (255, 255, 255), outline=color, width=4)
        draw.ellipse((x + 30, y + 30, x + 82, y + 82), fill=color)
        draw.text((x + 105, y + 28), title, font=font(25, True), fill=TEXT)
        draw.text((x + 105, y + 73), body, font=font(22), fill=MUTED, spacing=8)
    img.save(path)
    return path


def make_mobile_placeholders() -> Path:
    img, draw, path = save_canvas("mobile_demo_placeholders.png")
    draw.text((70, 55), "Demo Screenshot Slots", font=font(46, True), fill=TEXT)
    draw.text((72, 112), "Replace these frames with final phone screenshots before submission", font=font(24), fill=MUTED)
    frames = [("Feed", "short-form outfit video"), ("Battle", "matchup and rating"), ("Wardrobe", "AI item metadata"), ("Recommendation", "outfit scoring")]
    for i, (title, sub) in enumerate(frames):
        x = 125 + i * 365
        y = 195
        rounded(draw, (x, y, x + 260, y + 590), 38, DARK, outline=(60, 56, 52), width=4)
        rounded(draw, (x + 18, y + 38, x + 242, y + 535), 20, (242, 237, 230), outline=None, width=0)
        draw.rectangle((x + 18, y + 38, x + 242, y + 105), fill=(230, 222, 212))
        draw.text((x + 42, y + 62), title, font=font(25, True), fill=TEXT)
        draw.rectangle((x + 42, y + 160, x + 218, y + 395), outline=(180, 170, 160), width=3)
        write_center(draw, (x + 42, y + 160, x + 218, y + 395), "Final\nmobile\nscreenshot", font(22, True), fill=MUTED)
        draw.text((x + 42, y + 430), wrap_text(sub, 18), font=font(19), fill=MUTED, spacing=5)
        draw.ellipse((x + 116, y + 550, x + 144, y + 578), fill=(70, 67, 64))
    img.save(path)
    return path


def make_test_evidence() -> Path:
    img, draw, path = save_canvas("test_evidence_panel.png")
    draw.text((70, 55), "Verification Evidence", font=font(46, True), fill=TEXT)
    items = [
        ("Lint", "passed", "Python service lint checks passed", GREEN),
        ("Docker", "healthy", "Gateway, services, Redis, and MinIO running", GREEN),
        ("Core regression", "84 passed", "Gateway, auth, battle, engagement, streak, wardrobe", GREEN),
        ("Full suite", "116 / 119", "Three known non-demo gaps documented", GOLD),
        ("Health", "ok", "Gateway and service /health endpoints returned ok", GREEN),
        ("CI readiness", "covered", "Tests exercise gateway routing and service boundaries", GREEN),
    ]
    for i, (title, result, note, color) in enumerate(items):
        x = 90 + (i % 2) * 710
        y = 180 + (i // 2) * 190
        rounded(draw, (x, y, x + 625, y + 140), 22, (255, 255, 255), outline=(222, 214, 205), width=2)
        draw.ellipse((x + 30, y + 42, x + 86, y + 98), fill=color)
        draw.text((x + 110, y + 28), title, font=font(28, True), fill=TEXT)
        draw.text((x + 420, y + 30), result, font=font(25, True), fill=color)
        draw.text((x + 110, y + 78), note, font=font(20), fill=MUTED)
    img.save(path)
    return path


def make_architecture_layers() -> Path:
    img, draw, path = save_canvas("architecture_layers.png")
    draw.text((70, 55), "Runtime Layers", font=font(46, True), fill=TEXT)
    layers = [
        ("Client layer", "Expo mobile application", TERRACOTTA),
        ("Gateway layer", "Nginx routing, rate limits, security headers", GOLD),
        ("Business services", "User, Content, League, AI", SAGE),
        ("Infrastructure", "Redis, MinIO, metrics, volumes", BLUE),
        ("External ML runtime", "Outfit Transformer, VLM, Polyvore index", ROSE),
    ]
    for i, (title, body, color) in enumerate(layers):
        x = 180 + i * 245
        y = 240 + i * 75
        rounded(draw, (x, y, x + 880, y + 80), 18, (255, 255, 255), outline=color, width=4)
        draw.text((x + 28, y + 18), title, font=font(24, True), fill=TEXT)
        draw.text((x + 300, y + 22), body, font=font(22), fill=MUTED)
    img.save(path)
    return path


def generate_assets() -> dict[str, Path]:
    return {
        "architecture": make_architecture_map(),
        "loop": make_product_loop(),
        "services": make_service_grid(),
        "battle": make_battle_flow(),
        "wardrobe_ai": make_wardrobe_ai_flow(),
        "polyvore": make_polyvore_board(),
        "data": make_data_ownership(),
        "ops": make_observability_security(),
        "mobile": make_mobile_placeholders(),
        "tests": make_test_evidence(),
        "layers": make_architecture_layers(),
    }


SERVICES = [
    {
        "name": "User Service",
        "role": "Identity, social graph, wardrobe ownership, and user progression",
        "owns": "accounts, profiles, follows, notifications, achievements, XP, rank, MMR, wardrobe items",
        "apis": "auth, users, follows, notifications, wardrobe, achievements, internal user lookup and award APIs",
        "notes": "Other services never read its database; they request profile/follow/progression data through service APIs.",
    },
    {
        "name": "Content Service",
        "role": "Social outfit content and feed behavior",
        "owns": "posts, upload metadata, vibes, ratings, likes, comments, explore/following feed records",
        "apis": "posts, feed, vibes, ratings, likes, comments",
        "notes": "It hydrates user fields and follow status through User Service and notifies League Service when uploads belong to matchups.",
    },
    {
        "name": "League Service",
        "role": "Competitive fashion league and battle domain",
        "owns": "leagues, memberships, seasons, matchups, ranked queue, battle resolution state",
        "apis": "leagues, seasons, battles, ranked queue, WebSocket standings, internal attach-post API",
        "notes": "It stores post IDs as cross-service references and calls Content Service for rating data during resolution.",
    },
    {
        "name": "AI Service",
        "role": "Style preference learning and outfit recommendation intelligence",
        "owns": "swipe actions, style profile signals, wardrobe scoring requests, recommendation/cache metadata",
        "apis": "swipe, style profile, wardrobe score, recommend, fill-slot, Polyvore catalog retrieval",
        "notes": "Heavy model inference is delegated to the host ML helper so the service API remains lightweight and scalable.",
    },
]


INFRA = [
    ["Nginx API Gateway", "Public entry point, route proxy, security headers, rate limits, upload tuning, WebSocket proxy, internal route blocking."],
    ["Redis", "Shared cache for recommendation responses and AI scale-out behavior."],
    ["MinIO", "S3-compatible storage for original and processed wardrobe images."],
    ["Prometheus and Grafana", "Optional observability stack for request counts, latency histograms, service health, and dashboards."],
    ["Host ML Helper", "Local model runtime for FashionCLIP, VLM metadata extraction, Outfit Transformer compatibility, and Polyvore retrieval."],
]


PROPOSAL_ALIGNMENT = [
    ["Four business domains", "Preserved", "The final system still separates user/profile, content/feed, league/battle, and AI/recommendation responsibilities."],
    ["Dedicated wardrobe service", "Adjusted", "Wardrobe ownership is implemented inside User Service because wardrobe items are tightly tied to user identity, profile gender, and private media ownership."],
    ["Event bus", "Deferred", "The prototype uses REST, WebSockets, and callback-style processing. A message broker remains future work for production event delivery."],
    ["Production data stores", "Prototype equivalent", "Each service has its own SQLite WAL database for the demo. The boundary is ready for independent PostgreSQL migration."],
    ["AI model serving", "Improved split", "The AI API is separated from heavy local inference through the ML helper, which is more realistic for GPU-dependent workloads."],
]


COMMUNICATION_FLOWS = [
    ["Post upload", "Mobile -> Gateway -> Content Service -> User/League", "Content stores the post, awards post XP, and links the post to a battle matchup when applicable."],
    ["Feed hydration", "Mobile -> Gateway -> Content Service -> User Service", "Content returns posts plus public profile and follow-status fields without reading user data directly."],
    ["Battle resolution", "League Service -> Content Service -> User Service", "League compares post ratings, sets matchup result, awards XP/RP, updates standings, and sends notifications."],
    ["Wardrobe upload", "Mobile -> Gateway -> User Service -> MinIO -> AI callback", "The original image is stored first; AI metadata is added asynchronously so upload remains reliable."],
    ["Recommendation", "Mobile -> Gateway -> AI Service -> ML Helper", "AI Service ranks wardrobe/catalog candidates using model score, slot completeness, style, gender, and color signals."],
    ["Live updates", "Mobile <-> Gateway <-> WebSocket services", "Notifications and league standings can be pushed without polling."],
]


CHALLENGES = [
    ["Microservice boundaries", "A social app needs unified screens even when data is split.", "The project uses database-per-service ownership and explicit internal APIs for hydration and awards."],
    ["Cross-service references", "Direct foreign keys would couple independent databases.", "Cross-service IDs are stored as strings and resolved through APIs at runtime."],
    ["Battle post linking", "Posts are created in Content Service while matchups belong to League Service.", "A best-effort attach-post flow links uploads to unresolved matchups without rolling back the upload."],
    ["Heavy AI runtime", "Outfit Transformer and VLM inference are too heavy for normal API containers.", "AI Service remains API-focused while a host ML helper performs local model inference."],
    ["Wardrobe media quality", "Segmented images are useful for models but poor for user-facing UI.", "Original and processed media are separated so the app shows original images while models can use processed versions."],
    ["Recommendation quality", "Simple tag matching cannot judge full outfits well.", "Ranking combines Outfit Transformer compatibility, slot completeness, style tags, gender filtering, and color as a weak signal."],
    ["Security and internal routes", "Internal callbacks should not be reachable from public clients.", "The gateway blocks internal/callback paths, applies rate limits, and forwards request IDs."],
    ["Demo reliability", "Microservices make startup, dependencies, and tests more complex.", "Compose health checks, service /health endpoints, metrics, and focused regression tests support repeatable demos."],
]


TEST_RESULTS = [
    ["Service lint", "Passed", "Python service packages and service entrypoints passed ruff E/F/W checks."],
    ["Docker runtime", "Passed", "Gateway, four services, Redis, and MinIO built and started; services reported healthy."],
    ["Health endpoints", "Passed", "Gateway and service health responses returned ok; upstream checks reported reachable dependencies."],
    ["Core regression", "84 passed", "Gateway routing, auth, battle flow, engagement, post streak, and wardrobe ranking scenarios passed."],
    ["Complete test sweep", "116 passed / 3 known gaps", "The remaining gaps are follow-status edge behavior, a local helper import dependency, and virtual try-on endpoint coverage."],
]


REFERENCES = [
    ["Polyvore Outfits Dataset", "Large-scale user-curated fashion outfits used for compatibility and retrieval research.", "https://mariya.fyi/polyvore"],
    ["Polyvore Dataset for ACM MM 2017", "Documents outfit metadata, fill-in-the-blank tasks, and compatibility prediction files.", "https://github.com/xthan/polyvore-dataset"],
    ["OutfitTransformer", "Defines compatibility prediction and complementary item retrieval tasks used by the wardrobe AI runtime.", "https://openaccess.thecvf.com/content/WACV2023/papers/Sarkar_OutfitTransformer_Learning_Outfit_Representations_for_Fashion_Recommendation_WACV_2023_paper.pdf"],
]


REPORT_SECTIONS = [
    {
        "title": "1. Introduction",
        "paragraphs": [
            "Vibe is a mobile-first social fashion league platform. It combines short-form outfit posting, public feedback, weekly fashion themes, competitive league battles, personal wardrobe management, and AI-supported outfit intelligence. The system was implemented as a microservice application for the CENG-442 Microservice Architecture course.",
            "The original project proposal introduced Vibe as a bridge between social fashion discovery and game-like competition. The final implementation keeps that product direction, but focuses the deliverable around a working microservice backend, a mobile client that exercises the main flows, and an AI wardrobe pipeline that can score and complete outfits using local model infrastructure.",
            "At a product level, users can register, log in, upload outfit posts, view the feed, rate posts, follow other users, join league/battle flows, maintain wardrobe items, receive AI item metadata, and request wardrobe/catalog recommendations. At an architecture level, the system uses four core business microservices behind a gateway, with independent databases and supporting infrastructure for caching, object storage, observability, and local model inference.",
        ],
        "image": "loop",
    },
    {
        "title": "2. Final System Architecture",
        "paragraphs": [
            "The final architecture is organized around one public entry point and four business services. The React Native / Expo mobile app sends requests to the Nginx API Gateway. The gateway routes requests to User Service, Content Service, League Service, or AI Service. Supporting components such as Redis, MinIO, Prometheus, Grafana, and the host ML helper are infrastructure components, not additional business microservices.",
            "Each business service owns its database and exposes its own FastAPI application. This creates a clear database-per-service pattern: User Service owns user and wardrobe state, Content Service owns social content and feed state, League Service owns competition state, and AI Service owns recommendation/style intelligence state. Cross-service references are stored as UUID/string IDs instead of database foreign keys.",
            "The Docker Compose deployment starts the gateway, all four services, Redis, MinIO, and optional observability containers. Health checks make service readiness visible, and persistent volumes keep service databases and object storage separate. The gateway also centralizes upload limits, security headers, request ID forwarding, route-based rate limiting, and WebSocket proxying.",
            "The most important architecture deviation from a simple all-in-one AI service is the host ML helper. Heavy models and local indexes are loaded outside the API container. AI Service coordinates recommendation APIs and caching, while the helper performs FashionCLIP classification, VLM metadata extraction, Outfit Transformer compatibility scoring, and Polyvore catalog retrieval.",
        ],
        "image": "architecture",
        "table": {
            "headers": ["Design area", "Final status", "Explanation"],
            "rows": PROPOSAL_ALIGNMENT,
        },
    },
    {
        "title": "3. Microservice Descriptions",
        "paragraphs": [
            "The four business services map to independent ownership areas. The decomposition is intentionally domain-based rather than technical-layer-based. The gateway, cache, object storage, metrics stack, and model helper support the runtime but do not count as separate business services.",
        ],
        "image": "services",
        "service_details": True,
        "infra": True,
    },
    {
        "title": "4. Inter-Service Communication",
        "paragraphs": [
            "External clients communicate only with the gateway. Services communicate with each other through internal HTTP calls on the Docker network. JWT validation is shared so services can authenticate client requests without constantly calling User Service. Internal service-to-service endpoints remain blocked at the gateway.",
            "The project uses a mix of request/response APIs, WebSockets, and best-effort callback behavior. REST calls are used for hydration, XP/rank awards, post attachment, rating lookup, and AI recommendation requests. WebSockets are used for real-time notification and league standing updates. Wardrobe processing uses a callback-style pattern so the user can upload an item before all AI metadata is ready.",
        ],
        "image": "battle",
        "table": {
            "headers": ["Flow", "Communication path", "Implementation detail"],
            "rows": COMMUNICATION_FLOWS,
        },
        "image_after": "wardrobe_ai",
    },
    {
        "title": "5. Challenges and Solutions",
        "paragraphs": [
            "The project became more realistic as soon as the services had to cooperate. Most challenges came from maintaining independent service ownership while still giving the mobile app a smooth, unified product experience.",
        ],
        "table": {
            "headers": ["Challenge", "Why it mattered", "Solution"],
            "rows": CHALLENGES,
        },
        "image": "ops",
    },
    {
        "title": "6. Demo Screenshots / Test Results",
        "paragraphs": [
            "The backend can be demonstrated through Docker Compose. The expected live-demo path is: start the stack, check gateway health, log into the mobile application, show feed discovery, open a battle/matchup flow, show wardrobe items, and demonstrate AI recommendation or scoring.",
            "The verification evidence combines lint, Docker health, endpoint health checks, and integration tests. The core regression subset passed with 84 tests. A broader test sweep passed 116 of 119 tests; the remaining items are documented development gaps and not blockers for the main microservice demo flow.",
            "The presentation deck includes screenshot slots for final phone captures. These placeholders are deliberately visual: the team can drop the final mobile screenshots into the frames without changing the story of the deck.",
        ],
        "image": "tests",
        "table": {
            "headers": ["Verification item", "Result", "Evidence summary"],
            "rows": TEST_RESULTS,
        },
        "image_after": "mobile",
    },
    {
        "title": "7. Conclusion and Future Work",
        "paragraphs": [
            "The final Vibe implementation demonstrates a functional microservice system rather than only a conceptual architecture. It has a working mobile-facing API gateway, four independent business services, isolated databases, real service-to-service communication, WebSocket flows, object storage for wardrobe media, caching support, observability hooks, and an AI recommendation path that can use external model inference.",
            "The project also makes the tradeoffs visible. SQLite WAL is suitable for a course prototype and local demo, but PostgreSQL would be the correct production migration. HTTP and callbacks are easier to demonstrate than a broker, but an event bus would be stronger for post-created, rating-updated, notification, and AI-processing events. The host ML helper is practical for local GPU testing, but production would require containerized model serving and a model artifact registry.",
            "Future work should focus on PostgreSQL migration, asynchronous event delivery, CDN-backed object storage, containerized GPU model serving, stronger style-aware catalog tagging, richer Grafana dashboards, mobile UI automation, and further evaluation of wardrobe recommendation quality with larger human-labeled style sets.",
        ],
        "image": "data",
    },
]


STUDY_SECTIONS = [
    (
        "1. One-minute project explanation",
        [
            "Vibe is a social fashion league app. Users upload outfit videos, receive feedback, join themed leagues, compete in battles, and use a digital wardrobe with AI-supported outfit recommendations.",
            "The system is built with four business microservices: User, Content, League, and AI. Nginx is the gateway. Redis, MinIO, Prometheus, Grafana, and the ML helper are infrastructure pieces.",
            "The most important architectural idea is ownership: each service owns its own data and other services ask through APIs instead of sharing tables.",
        ],
    ),
    (
        "2. What each service does",
        [
            "User Service owns identity and long-lived user state: auth, profile, follow graph, notifications, XP, rank/MMR, achievements, and wardrobe records.",
            "Content Service owns public social content: outfit posts, media metadata, vibes, ratings, likes, comments, and feed logic.",
            "League Service owns the competition domain: leagues, seasons, ranked queue, matchups, battles, battle feed, and standings.",
            "AI Service owns style intelligence: swipe learning, style profile, wardrobe scoring, fill-slot recommendations, and Polyvore catalog retrieval.",
        ],
    ),
    (
        "3. Key flows to explain in Q&A",
        [
            "Post upload: the mobile app sends the upload through the gateway. Content Service stores the post, then awards XP through User Service and optionally links the post to a League matchup.",
            "Battle resolution: League Service reads matchup post IDs, fetches ratings from Content Service, determines the winner, awards XP/RP through User Service, and broadcasts standings.",
            "Feed hydration: Content Service owns posts, but profile/follow information comes from User Service through internal APIs. This avoids direct database sharing.",
            "Wardrobe upload: User Service stores the item and MinIO object first. AI processing happens later and returns category/name/tags/colors/embedding metadata through callback behavior.",
            "Recommendation: AI Service receives wardrobe context, calls the ML helper, and combines model compatibility with slot completeness, style tags, gender filtering, and color signal.",
        ],
    ),
    (
        "4. AI details you should know",
        [
            "VLM is used mainly for wardrobe item metadata such as item naming, style tags, material, pattern, and descriptive notes.",
            "Category classification is supported by a fashion image classifier when available; VLM can help but should not be the only category source.",
            "Outfit Transformer is used for two important tasks: compatibility prediction (does the outfit work?) and complementary item retrieval (what item completes this partial outfit?).",
            "Polyvore is useful because it contains human-curated outfits, so it gives the recommendation system examples of items that go together.",
            "If the runtime reports a heuristic or lightweight backend, that is a fallback. The best demo path should show the real Outfit Transformer backend when available.",
        ],
    ),
    (
        "5. Architecture talking points",
        [
            "The gateway is not counted as a business microservice; it is an infrastructure entry point.",
            "Redis, MinIO, Prometheus, Grafana, and the host ML helper are also infrastructure, not business services.",
            "The project uses SQLite per service for the prototype, but the service boundary allows independent PostgreSQL migration later.",
            "The project currently uses REST, WebSockets, and callbacks instead of a message broker. A broker is a planned future improvement.",
            "Internal endpoints are blocked at the gateway because they are trusted service-to-service routes, not public API.",
        ],
    ),
    (
        "6. Likely instructor questions and good answers",
        [
            "Why microservices instead of one backend? Because user state, content/feed, competition, and AI workloads have different ownership, scaling needs, and failure modes.",
            "How do services avoid database coupling? They store only cross-service IDs and use internal APIs for hydration, awards, and post lookup.",
            "Why is the ML helper outside Docker? Local GPU/model dependencies are heavy; separating them keeps the API service lightweight while still enabling model-backed demos.",
            "What is the biggest weakness? The current prototype still uses SQLite and synchronous HTTP. Production should use PostgreSQL and an event bus.",
            "What proves it works? Docker health checks, gateway routing tests, auth tests, battle flow tests, wardrobe ranking tests, and manual mobile demo flows.",
        ],
    ),
]


def set_cell_shading(cell, fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_margins(cell, top=110, start=110, bottom=110, end=110):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for m, v in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{m}"))
        if node is None:
            node = OxmlElement(f"w:{m}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(v))
        node.set(qn("w:type"), "dxa")


def set_doc_defaults(doc: Document):
    sec = doc.sections[0]
    sec.top_margin = Inches(0.65)
    sec.bottom_margin = Inches(0.65)
    sec.left_margin = Inches(0.75)
    sec.right_margin = Inches(0.75)
    styles = doc.styles
    styles["Normal"].font.name = "Arial"
    styles["Normal"].font.size = Pt(10.3)
    styles["Normal"].paragraph_format.space_after = Pt(5)
    for style_name, size, color in [
        ("Heading 1", 16, TERRACOTTA),
        ("Heading 2", 12.5, TEXT),
        ("Heading 3", 11.2, TEXT),
    ]:
        style = styles[style_name]
        style.font.name = "Arial"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(*color)
        style.paragraph_format.space_before = Pt(10)
        style.paragraph_format.space_after = Pt(5)


def add_doc_cover(doc: Document, title: str, subtitle: str):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(COURSE)
    r.bold = True
    r.font.size = Pt(15)
    r.font.color.rgb = RGBColor(*TERRACOTTA)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Submission 2 - Implementation Report" if "Study" not in title else "Technical Study Guide")
    r.bold = True
    r.font.size = Pt(13)
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(title)
    r.bold = True
    r.font.size = Pt(24)
    r.font.color.rgb = RGBColor(*TEXT)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(subtitle)
    r.font.size = Pt(13)
    r.font.color.rgb = RGBColor(*MUTED)
    doc.add_paragraph()
    add_doc_table(
        doc,
        ["Field", "Value"],
        [
            ["Course", COURSE],
            ["Instructor", INSTRUCTOR],
            ["Term", TERM],
            ["Project", PROJECT],
            ["Team", TEAM],
        ],
        widths=[1.4, 5.6],
    )


def add_doc_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.autofit = True
    hdr = table.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = h
        set_cell_shading(hdr[i], "F2EDE6")
        set_cell_margins(hdr[i])
        hdr[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for p in hdr[i].paragraphs:
            for r in p.runs:
                r.bold = True
                r.font.name = "Arial"
                r.font.size = Pt(9.3)
    for row in rows:
        cells = table.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = str(val)
            set_cell_margins(cells[i])
            cells[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for p in cells[i].paragraphs:
                for r in p.runs:
                    r.font.name = "Arial"
                    r.font.size = Pt(8.8)
    if widths:
        for row in table.rows:
            for idx, width in enumerate(widths):
                row.cells[idx].width = Inches(width)
    doc.add_paragraph()


def add_callout(doc: Document, label: str, text: str):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    set_cell_shading(cell, "FFF4EC")
    set_cell_margins(cell, 150, 170, 150, 170)
    p = cell.paragraphs[0]
    r = p.add_run(label + ": ")
    r.bold = True
    r.font.color.rgb = RGBColor(*TERRACOTTA)
    p.add_run(text)
    doc.add_paragraph()


def add_image(doc: Document, assets: dict[str, Path], key: str, width=6.6):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run()
    r.add_picture(str(assets[key]), width=Inches(width))
    p.paragraph_format.space_after = Pt(4)


def build_report_docx(assets: dict[str, Path]) -> Path:
    path = OUT / "CENG442_Sub2_Implementation_Report.docx"
    doc = Document()
    set_doc_defaults(doc)
    add_doc_cover(doc, PROJECT, SUBTITLE)
    doc.add_page_break()
    doc.add_heading("Table of Contents", level=1)
    for section in REPORT_SECTIONS:
        doc.add_paragraph(section["title"], style="List Number")
    doc.add_page_break()

    for section in REPORT_SECTIONS:
        doc.add_heading(section["title"], level=1)
        for text in section.get("paragraphs", []):
            doc.add_paragraph(text)
        if section.get("image"):
            add_image(doc, assets, section["image"])
        if section.get("table"):
            add_doc_table(doc, section["table"]["headers"], section["table"]["rows"])
        if section.get("service_details"):
            for service in SERVICES:
                doc.add_heading(service["name"], level=2)
                add_callout(doc, "Role", service["role"])
                add_doc_table(
                    doc,
                    ["Owned data", "Representative APIs", "Boundary note"],
                    [[service["owns"], service["apis"], service["notes"]]],
                    widths=[2.0, 2.25, 2.4],
                )
        if section.get("infra"):
            doc.add_heading("Infrastructure components", level=2)
            add_doc_table(doc, ["Component", "Purpose"], INFRA, widths=[1.9, 4.7])
        if section.get("image_after"):
            add_image(doc, assets, section["image_after"])

    doc.add_heading("Reference Notes", level=1)
    doc.add_paragraph("These public references were used only to describe the dataset/model context behind the wardrobe AI component.")
    add_doc_table(doc, ["Reference", "Why it matters", "URL"], REFERENCES, widths=[1.6, 3.2, 1.8])
    doc.save(path)
    return path


def build_study_guide_docx(assets: dict[str, Path]) -> Path:
    path = OUT / "CENG442_Sub2_Study_Guide.docx"
    doc = Document()
    set_doc_defaults(doc)
    add_doc_cover(doc, "Vibe Technical Study Guide", "Service roles, data flows, AI details, and Q&A preparation")
    doc.add_page_break()
    add_image(doc, assets, "layers")
    for title, paragraphs in STUDY_SECTIONS:
        doc.add_heading(title, level=1)
        for text in paragraphs:
            doc.add_paragraph(text, style="List Bullet")
    doc.add_heading("Fast mental model", level=1)
    add_doc_table(
        doc,
        ["Question", "Short answer"],
        [
            ["What is the system?", "A microservice-based social fashion competition platform with wardrobe AI."],
            ["How many business services?", "Four: User, Content, League, and AI."],
            ["What is the gateway?", "Infrastructure entry point, not a business service."],
            ["What does AI actually do?", "Item metadata, outfit compatibility scoring, wardrobe completion, and catalog retrieval."],
            ["What should future work improve first?", "PostgreSQL, event bus, production model serving, and better mobile test automation."],
        ],
        widths=[2.1, 4.5],
    )
    add_image(doc, assets, "wardrobe_ai")
    doc.save(path)
    return path


def pdf_styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle("Cover", parent=styles["Title"], fontSize=22, leading=27, alignment=TA_CENTER, textColor=colors.HexColor("#2C2C2C")))
    styles.add(ParagraphStyle("Subtle", parent=styles["BodyText"], fontSize=10.2, leading=14, textColor=colors.HexColor("#6B6B6B"), alignment=TA_CENTER))
    styles.add(ParagraphStyle("H1x", parent=styles["Heading1"], fontSize=15, leading=19, textColor=colors.HexColor("#E27A5F"), spaceBefore=9, spaceAfter=6))
    styles.add(ParagraphStyle("H2x", parent=styles["Heading2"], fontSize=11.5, leading=15, textColor=colors.HexColor("#2C2C2C"), spaceBefore=7, spaceAfter=4))
    styles.add(ParagraphStyle("Bodyx", parent=styles["BodyText"], fontSize=9.4, leading=13.2, alignment=TA_LEFT, spaceAfter=6))
    styles.add(ParagraphStyle("Smallx", parent=styles["BodyText"], fontSize=7.8, leading=10.2, alignment=TA_LEFT))
    return styles


def para(text: str, style):
    return Paragraph(html.escape(text), style)


def pdf_table(headers, rows, col_widths=None):
    styles = pdf_styles()
    data = [[Paragraph(html.escape(str(c)), styles["Smallx"]) for c in headers]]
    for row in rows:
        data.append([Paragraph(html.escape(str(c)), styles["Smallx"]) for c in row])
    if col_widths is None:
        usable = 6.7 * inch
        col_widths = [usable / len(headers)] * len(headers)
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F2EDE6")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#2C2C2C")),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D8CEC4")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return tbl


def add_pdf_cover(story, title: str, subtitle: str, styles):
    story.extend(
        [
            Spacer(1, 0.75 * inch),
            Paragraph(COURSE, styles["Cover"]),
            Paragraph("Submission 2 - Implementation Report" if "Study" not in title else "Technical Study Guide", styles["Subtle"]),
            Spacer(1, 0.25 * inch),
            Paragraph(title, styles["Cover"]),
            Paragraph(subtitle, styles["Subtle"]),
            Spacer(1, 0.25 * inch),
            pdf_table(
                ["Field", "Value"],
                [
                    ["Course", COURSE],
                    ["Instructor", INSTRUCTOR],
                    ["Term", TERM],
                    ["Project", PROJECT],
                    ["Team", TEAM],
                ],
                [1.55 * inch, 5.05 * inch],
            ),
            PageBreak(),
        ]
    )


def build_report_pdf(assets: dict[str, Path]) -> Path:
    path = OUT / "CENG442_Sub2_Implementation_Report.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4, rightMargin=38, leftMargin=38, topMargin=38, bottomMargin=38)
    styles = pdf_styles()
    story = []
    add_pdf_cover(story, PROJECT, SUBTITLE, styles)
    story.append(Paragraph("Table of Contents", styles["H1x"]))
    story.extend([para(s["title"], styles["Bodyx"]) for s in REPORT_SECTIONS])
    story.append(PageBreak())

    for section in REPORT_SECTIONS:
        story.append(Paragraph(html.escape(section["title"]), styles["H1x"]))
        for text in section.get("paragraphs", []):
            story.append(para(text, styles["Bodyx"]))
        if section.get("image"):
            story.append(PdfImage(str(assets[section["image"]]), width=6.7 * inch, height=3.78 * inch))
            story.append(Spacer(1, 0.08 * inch))
        if section.get("table"):
            story.append(pdf_table(section["table"]["headers"], section["table"]["rows"]))
            story.append(Spacer(1, 0.08 * inch))
        if section.get("service_details"):
            for service in SERVICES:
                story.append(Paragraph(html.escape(service["name"]), styles["H2x"]))
                story.append(para(service["role"], styles["Bodyx"]))
                story.append(
                    pdf_table(
                        ["Owned data", "Representative APIs", "Boundary note"],
                        [[service["owns"], service["apis"], service["notes"]]],
                        [2.0 * inch, 2.1 * inch, 2.6 * inch],
                    )
                )
        if section.get("infra"):
            story.append(Paragraph("Infrastructure components", styles["H2x"]))
            story.append(pdf_table(["Component", "Purpose"], INFRA, [1.8 * inch, 4.9 * inch]))
        if section.get("image_after"):
            story.append(PdfImage(str(assets[section["image_after"]]), width=6.7 * inch, height=3.78 * inch))
            story.append(Spacer(1, 0.08 * inch))
    story.append(PageBreak())
    story.append(Paragraph("Reference Notes", styles["H1x"]))
    story.append(para("These public references were used only to describe the dataset/model context behind the wardrobe AI component.", styles["Bodyx"]))
    story.append(pdf_table(["Reference", "Why it matters", "URL"], REFERENCES, [1.5 * inch, 3.1 * inch, 2.1 * inch]))
    doc.build(story)
    return path


def build_study_guide_pdf(assets: dict[str, Path]) -> Path:
    path = OUT / "CENG442_Sub2_Study_Guide.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4, rightMargin=38, leftMargin=38, topMargin=38, bottomMargin=38)
    styles = pdf_styles()
    story = []
    add_pdf_cover(story, "Vibe Technical Study Guide", "Service roles, data flows, AI details, and Q&A preparation", styles)
    story.append(PdfImage(str(assets["layers"]), width=6.7 * inch, height=3.78 * inch))
    for title, paragraphs in STUDY_SECTIONS:
        story.append(Paragraph(html.escape(title), styles["H1x"]))
        story.append(
            ListFlowable(
                [ListItem(para(p, styles["Bodyx"])) for p in paragraphs],
                bulletType="bullet",
                leftIndent=18,
            )
        )
    story.append(Paragraph("Fast mental model", styles["H1x"]))
    story.append(
        pdf_table(
            ["Question", "Short answer"],
            [
                ["What is the system?", "A microservice-based social fashion competition platform with wardrobe AI."],
                ["How many business services?", "Four: User, Content, League, and AI."],
                ["What is the gateway?", "Infrastructure entry point, not a business service."],
                ["What does AI actually do?", "Item metadata, outfit compatibility scoring, wardrobe completion, and catalog retrieval."],
                ["What should future work improve first?", "PostgreSQL, event bus, production model serving, and better mobile test automation."],
            ],
            [2.0 * inch, 4.7 * inch],
        )
    )
    story.append(PdfImage(str(assets["wardrobe_ai"]), width=6.7 * inch, height=3.78 * inch))
    doc.build(story)
    return path


SLIDES = [
    {
        "kicker": "OVERVIEW",
        "title": "Vibe turns outfit posting into a competitive fashion loop.",
        "bullets": ["Short-form outfit feed", "Digital wardrobe", "League battles", "AI outfit intelligence"],
        "asset": "loop",
    },
    {
        "kicker": "PROBLEM",
        "title": "Fashion apps rarely connect wardrobe context, feedback, and competition.",
        "bullets": ["Social apps show outfits but do not understand the wardrobe.", "Wardrobe tools organize items but rarely create community loops.", "Recommendation systems need visual compatibility, not only tags."],
        "asset": "polyvore",
    },
    {
        "kicker": "PRODUCT",
        "title": "The implemented product has four visible user modules.",
        "bullets": ["Feed: video posts, likes, comments, ratings, follows", "Battles: matchups, league context, standings, XP/RP", "Wardrobe: item upload, metadata, edit, save", "AI: score outfits, complete missing slots, query catalog"],
        "asset": "mobile",
    },
    {
        "kicker": "ARCHITECTURE",
        "title": "One gateway routes to four business microservices.",
        "bullets": ["Gateway centralizes public traffic.", "Each business service owns a separate database.", "Infrastructure supports cache, storage, metrics, and model runtime."],
        "asset": "architecture",
    },
    {
        "kicker": "SERVICES",
        "title": "The decomposition follows domain ownership, not technical layers.",
        "bullets": ["User: identity and progression", "Content: social posts and feed", "League: competition state", "AI: recommendation intelligence"],
        "asset": "services",
    },
    {
        "kicker": "DEPLOYMENT",
        "title": "Docker Compose gives the demo a repeatable production-like runtime.",
        "bullets": ["Health checks gate startup.", "Volumes isolate service data.", "Redis and MinIO support AI/cache/media needs.", "Observability can be enabled when needed."],
        "asset": "layers",
    },
    {
        "kicker": "COMMUNICATION",
        "title": "Services collaborate through APIs, callbacks, and WebSockets.",
        "bullets": ["No service reads another service database.", "Internal routes are blocked at the gateway.", "Request IDs support tracing across services."],
        "asset": "battle",
    },
    {
        "kicker": "BATTLE FLOW",
        "title": "Battle resolution crosses services without breaking ownership.",
        "bullets": ["Content owns posts and ratings.", "League owns matchups and winners.", "User owns XP, RP, rank, and notifications."],
        "asset": "battle",
    },
    {
        "kicker": "WARDROBE AI",
        "title": "Wardrobe intelligence separates user media from model-ready processing.",
        "bullets": ["Original media remains user-facing.", "AI callback adds metadata asynchronously.", "ML helper performs heavy model inference."],
        "asset": "wardrobe_ai",
    },
    {
        "kicker": "RECOMMENDER",
        "title": "Polyvore and Outfit Transformer provide the visual compatibility backbone.",
        "bullets": ["Compatibility prediction scores full outfits.", "Complementary item retrieval completes partial outfits.", "Ranking adds slot, style, gender, and color signals."],
        "asset": "polyvore",
    },
    {
        "kicker": "DATA",
        "title": "Data ownership is explicit and defendable.",
        "bullets": ["Separate databases per service.", "Cross-service references are IDs.", "Object media and cache stay in infrastructure components."],
        "asset": "data",
    },
    {
        "kicker": "OPERATIONS",
        "title": "The runtime includes security, observability, and scaling hooks.",
        "bullets": ["Gateway hardening", "Prometheus metrics", "Redis recommendation cache", "AI service scale-out path"],
        "asset": "ops",
    },
    {
        "kicker": "DEMO",
        "title": "The demo path shows the complete product loop.",
        "bullets": ["Feed and follows", "Battle and rating", "Wardrobe upload", "AI recommendation"],
        "asset": "mobile",
    },
    {
        "kicker": "VERIFICATION",
        "title": "The implementation is backed by lint, health checks, and integration tests.",
        "bullets": ["Service lint passed.", "Docker runtime healthy.", "Core regression suite passed.", "Known non-demo gaps are documented."],
        "asset": "tests",
    },
    {
        "kicker": "CHALLENGES",
        "title": "The main work was keeping a unified product over independent services.",
        "bullets": ["Boundary design", "Battle post-linking", "Heavy AI runtime", "Original vs processed media", "Recommendation quality"],
        "asset": "architecture",
    },
    {
        "kicker": "NEXT",
        "title": "The prototype is demo-ready and has clear production next steps.",
        "bullets": ["PostgreSQL migration", "Event bus for domain events", "Containerized GPU model serving", "Production object storage/CDN", "Mobile UI automation"],
        "asset": "layers",
    },
]


def ppt_set_bg(slide, color=BG):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = PptRGBColor(*color)


def ppt_text(slide, x, y, w, h, text, size=24, bold=False, color=TEXT, align=None):
    box = slide.shapes.add_textbox(PptInches(x), PptInches(y), PptInches(w), PptInches(h))
    tf = box.text_frame
    tf.clear()
    tf.margin_left = PptInches(0.02)
    tf.margin_right = PptInches(0.02)
    tf.margin_top = PptInches(0.02)
    tf.margin_bottom = PptInches(0.02)
    p = tf.paragraphs[0]
    p.alignment = align or PP_ALIGN.LEFT
    run = p.add_run()
    run.text = text
    run.font.name = "Arial"
    run.font.size = PptPt(size)
    run.font.bold = bold
    run.font.color.rgb = PptRGBColor(*color)
    return box


def ppt_bullet_box(slide, x, y, w, h, bullets, accent=TERRACOTTA):
    box = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE, PptInches(x), PptInches(y), PptInches(w), PptInches(h))
    box.fill.solid()
    box.fill.fore_color.rgb = PptRGBColor(255, 255, 255)
    box.line.color.rgb = PptRGBColor(225, 214, 204)
    tf = box.text_frame
    tf.clear()
    tf.margin_left = PptInches(0.22)
    tf.margin_right = PptInches(0.16)
    tf.margin_top = PptInches(0.16)
    tf.margin_bottom = PptInches(0.16)
    for i, b in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = b
        p.level = 0
        p.space_after = PptPt(5)
        p.font.name = "Arial"
        p.font.size = PptPt(12)
        p.font.color.rgb = PptRGBColor(*TEXT)
    strip = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.RECTANGLE, PptInches(x), PptInches(y), PptInches(0.08), PptInches(h))
    strip.fill.solid()
    strip.fill.fore_color.rgb = PptRGBColor(*accent)
    strip.line.fill.background()


def build_presentation_pptx(assets: dict[str, Path]) -> Path:
    path = OUT / "CENG442_Sub2_Presentation.pptx"
    prs = Presentation()
    prs.slide_width = PptInches(13.333)
    prs.slide_height = PptInches(7.5)
    blank = prs.slide_layouts[6]
    for i, spec in enumerate(SLIDES, start=1):
        slide = prs.slides.add_slide(blank)
        ppt_set_bg(slide)
        ppt_text(slide, 0.55, 0.35, 1.8, 0.28, spec["kicker"], 10, True, TERRACOTTA)
        ppt_text(slide, 0.55, 0.63, 5.55, 1.35, spec["title"], 20, True, TEXT)
        ppt_bullet_box(slide, 0.55, 4.98, 5.45, 1.9, spec["bullets"], TERRACOTTA)
        slide.shapes.add_picture(str(assets[spec["asset"]]), PptInches(6.2), PptInches(0.6), width=PptInches(6.55), height=PptInches(5.95))
        ppt_text(slide, 12.4, 7.05, 0.45, 0.2, f"{i:02d}", 9, False, MUTED, PP_ALIGN.RIGHT)
    prs.save(path)
    return path


def build_presentation_pdf(assets: dict[str, Path]) -> Path:
    path = OUT / "CENG442_Sub2_Presentation.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=landscape(A4), rightMargin=28, leftMargin=28, topMargin=26, bottomMargin=24)
    styles = pdf_styles()
    story = []
    for i, spec in enumerate(SLIDES, start=1):
        story.append(Paragraph(f"{spec['kicker']} - {spec['title']}", styles["H1x"]))
        story.append(PdfImage(str(assets[spec["asset"]]), width=7.4 * inch, height=4.16 * inch))
        story.append(
            ListFlowable(
                [ListItem(para(b, styles["Bodyx"])) for b in spec["bullets"]],
                bulletType="bullet",
                leftIndent=18,
            )
        )
        story.append(para(f"Slide {i}", styles["Smallx"]))
        if i != len(SLIDES):
            story.append(PageBreak())
    doc.build(story)
    return path


def render_slide_preview(spec: dict, assets: dict[str, Path], index: int) -> Image.Image:
    base = Image.new("RGB", (1280, 720), BG)
    d = ImageDraw.Draw(base)
    d.text((52, 36), spec["kicker"], font=font(16, True), fill=TERRACOTTA)
    d.text((52, 72), wrap_text(spec["title"], 34), font=font(28, True), fill=TEXT, spacing=6)
    try:
        asset = Image.open(assets[spec["asset"]]).convert("RGB")
        asset = ImageOps.contain(asset, (630, 570), Image.Resampling.LANCZOS)
        base.paste(asset, (595 + (630 - asset.width) // 2, 58 + (570 - asset.height) // 2))
    except Exception:
        rounded(d, (600, 80, 1220, 600), 20, (235, 230, 224), outline=(200, 192, 184), width=3)
    bx, by, bw, bh = 52, 478, 520, 178
    rounded(d, (bx, by, bx + bw, by + bh), 18, (255, 255, 255), outline=(222, 214, 205), width=2)
    d.rectangle((bx, by, bx + 10, by + bh), fill=TERRACOTTA)
    y = by + 18
    for bullet in spec["bullets"][:4]:
        wrapped = textwrap.wrap(bullet, width=44, break_long_words=False)
        d.ellipse((bx + 24, y + 8, bx + 35, y + 19), fill=TERRACOTTA)
        d.text((bx + 48, y), "\n".join(wrapped), font=font(15), fill=TEXT, spacing=3)
        y += max(24, len(wrapped) * 19 + 7)
    d.text((1190, 675), f"{index:02d}", font=font(14), fill=MUTED)
    return base


def build_contact_sheet(assets: dict[str, Path]) -> Path:
    thumbs = []
    for i, spec in enumerate(SLIDES, start=1):
        preview = render_slide_preview(spec, assets, i)
        preview_path = QA / f"slide_{i:02d}.png"
        preview.save(preview_path)
        thumbs.append(preview.resize((400, 225), Image.Resampling.LANCZOS))
    sheet = Image.new("RGB", (4 * 420 + 30, 4 * 250 + 30), (238, 233, 226))
    for i, thumb in enumerate(thumbs):
        x = 18 + (i % 4) * 420
        y = 18 + (i // 4) * 250
        sheet.paste(thumb, (x, y))
    path = QA / "presentation_contact_sheet.png"
    sheet.save(path)
    return path


def build_all():
    assets = generate_assets()
    outputs = {
        "report_docx": build_report_docx(assets),
        "report_pdf": build_report_pdf(assets),
        "presentation_pptx": build_presentation_pptx(assets),
        "presentation_pdf": build_presentation_pdf(assets),
        "study_docx": build_study_guide_docx(assets),
        "study_pdf": build_study_guide_pdf(assets),
        "contact_sheet": build_contact_sheet(assets),
    }
    manifest = {
        "deliverables": {k: str(v) for k, v in outputs.items() if k != "contact_sheet"},
        "qa": {"presentation_contact_sheet": str(outputs["contact_sheet"])},
        "assets": {k: str(v) for k, v in assets.items()},
    }
    (OUT / "artifact_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return outputs


if __name__ == "__main__":
    outputs = build_all()
    print("Generated final package:")
    for key, value in outputs.items():
        print(f"{key}: {value}")
