"""从课程 CSV 构建本地图文库。行号始终对应原 CSV 数据行（从 1 开始）。"""
import argparse
import csv
import hashlib
import io
import os
import sqlite3
import time
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")
import numpy as np
from PIL import Image
from clip import CLIP

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "gallery"
INDEX = CACHE / "index.db"
SOURCE = ROOT / "data.csv"
# 每批最多编码 4 条，控制 CPU 推理的内存占用。批次大小不限制检索时的候选数量。
BATCH = 4


def records():
    # utf-8-sig 去掉 CSV 首列前的 BOM，否则读不到 article_id。
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 20000 or len({r["article_id"] for r in rows}) != len(rows):
        raise ValueError("请使用老师提供的 20,000 行原始 data.csv，且编号必须唯一。")
    return rows


def description(row):
    # 与教师测试的 caption + headline 顺序一致，空说明自然回退到标题。
    return (row["caption"] + " " + row["headline"]).strip()


def initialize(db, rows):
    # 将向量和原始记录绑定在同一行。NULL 表示尚未编码，绝不参与排名。
    db.execute("""CREATE TABLE IF NOT EXISTS gallery (
        id INTEGER PRIMARY KEY, article_id TEXT UNIQUE, caption TEXT, headline TEXT,
        url TEXT, image_path TEXT, img_feature BLOB, text_feature BLOB)""")
    db.execute("CREATE TABLE IF NOT EXISTS version (digest TEXT)")
    # 数据库的 id 与 CSV 行号绑定。即使只改变两行的顺序，也不能继续沿用原来的索引。
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    old = db.execute("SELECT digest FROM version").fetchone()
    if old:
        if old[0] != digest:
            raise ValueError("CSV 已变化，请移走 gallery/index.db 后重新建库。")
        return
    with db:
        db.executemany("INSERT INTO gallery VALUES (?,?,?,?,?,NULL,NULL,NULL)",
                       ((i, r["article_id"], r["caption"], r["headline"], r["url"])
                        for i, r in enumerate(rows, 1)))
        db.execute("INSERT INTO version VALUES (?)", (digest,))


def image_file(row, download):
    """优先复用本地图片。允许可正常解码的新版图片，记录与 CSV 的哈希差异。"""
    name = Path(row["image_path"]).name
    target = ROOT / "raw" / "images" / name
    demo = ROOT / "demo_data" / "images" / name
    path = demo if demo.is_file() else target
    if path.is_file():
        data = path.read_bytes()
    elif download:
        with urlopen(row["image_url"], timeout=15) as response:
            data = response.read(16 * 1024 * 1024 + 1)
    else:
        return None
    if len(data) > 16 * 1024 * 1024:
        raise ValueError("图片超过 16 MiB")
    # 完整解码像素，避免仅凭文件头接受截断的 JPEG 或错误页面。
    with Image.open(io.BytesIO(data)) as image:
        image.load()
    actual = hashlib.sha256(data).hexdigest()
    if actual != row["image_sha256"]:
        CACHE.mkdir(parents=True, exist_ok=True)
        with (CACHE / "hash_mismatch.log").open("a", encoding="utf-8") as log:
            log.write(f"{row['article_id']},{row['image_sha256']},{actual}\n")
    if not path.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        # 先写临时文件，写完再改名。下载中断后，下次扫描不会把半张图片当成完整文件。
        temp = target.with_suffix(".part")
        temp.write_bytes(data)
        temp.replace(target)
    return path.relative_to(ROOT).as_posix()


def vector_bytes(vector):
    if vector.shape != (512,) or not np.isfinite(vector).all():
        raise ValueError("特征维度或数值异常")
    # 固定字节序和浮点精度，读取端 features.py 的 np.frombuffer 按同一格式还原向量。
    return vector.astype("<f4").tobytes()


def build(db, model, rows, local):
    # 每个批次独立提交，中断后只计算空缺向量。图片缺失不影响图搜文。
    state = db.execute("SELECT id,image_path,text_feature IS NOT NULL FROM gallery ORDER BY id").fetchall()
    # 目录只扫描一次，跳过尚未下载的文件，尤其适合在 Windows 上离线预览。
    available = {p.name for folder in (ROOT/"demo_data"/"images", ROOT/"raw"/"images")
                 for p in folder.glob("*.jpg")}
    failed = 0
    network = not local
    with (CACHE / "errors.log").open("a", encoding="utf8") as errors:
        for start in range(0, len(state), BATCH):
            texts, images = [], []
            for i, old_path, has_text in state[start:start+BATCH]:
                # SQLite 数据行从 1 开始，Python 列表从 0 开始。跳过记录时也要保留原始行号。
                row = rows[i-1]
                if old_path:
                    if (ROOT / old_path).is_file() and has_text:
                        continue
                    # 本地文件被移动时，不能再把它作为文搜图的候选。
                    with db:
                        db.execute("UPDATE gallery SET image_path=NULL,img_feature=NULL WHERE id=?", (i,))
                # --local 只处理本地已有的图文对。完整建库遇到网络中断时，仍可继续编码独立的文本。
                if not network and Path(row["image_path"]).name not in available:
                    if not local and not has_text:
                        texts.append((i, description(row)))
                    continue
                loaded = False
                try:
                    path = image_file(row, network)
                    if path:
                        pixels = model.preprocess_image(ROOT / path)
                        images.append((i, path, pixels))
                        loaded = True
                        failed = 0
                except (OSError, HTTPException, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
                    print(i, row["article_id"], exc, file=errors, flush=True)
                    failed += 1
                    if network and failed >= 10:
                        print("连续失败 10 次，暂停本轮下载，继续处理文本和本地图片。", flush=True)
                        network = False
                    elif network:
                        time.sleep(1)
                if not has_text and (not local or loaded):
                    texts.append((i, description(row)))
            # 图片和文本可能缺失不同的行。各自保存原行号，再把批次输出按相同顺序写回数据库。
            if texts:
                features = model.encode_text([t for _, t in texts])
                with db:
                    db.executemany("UPDATE gallery SET text_feature=? WHERE id=?",
                                   [(vector_bytes(v), i) for (i, _), v in zip(texts, features)])
            if images:
                # 单张预处理结果已有批次维 [1,3,224,224]，沿第 0 维拼成 [B,3,224,224]。
                features = model.image_encoder(np.concatenate([p for _, _, p in images]))
                with db:
                    db.executemany("UPDATE gallery SET image_path=?,img_feature=? WHERE id=?",
                                   [(path, vector_bytes(v), i) for (i, path, _), v in zip(images, features)])
            if not local and (start + BATCH) % 100 == 0:
                print(f"已扫描 {start+BATCH}/{len(rows)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="只编码本地已有的图文对")
    parser.add_argument("--status", action="store_true", help="仅查看索引进度")
    args = parser.parse_args()
    CACHE.mkdir(exist_ok=True)
    rows = records()
    with sqlite3.connect(INDEX) as db:
        initialize(db, rows)
        if not args.status:
            build(db, CLIP(), rows, args.local)
        total, texts, images = db.execute("SELECT count(*),count(text_feature),count(img_feature) FROM gallery").fetchone()
        print(f"总记录 {total}，文本向量 {texts}，图像向量 {images}")
        if images < total and not (args.local or args.status):
            raise SystemExit("原图尚未齐全。查看 gallery/errors.log，恢复网络或补齐 raw/images 后重跑。")


if __name__ == "__main__":
    main()
