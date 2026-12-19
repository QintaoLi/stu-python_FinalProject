"""FastAPI 图文检索服务。模型只在启动时加载一次，查询时读取最新已提交的向量。"""
import base64
import html
import io
import sqlite3
from contextlib import asynccontextmanager, closing
from threading import Lock
from typing import Optional

from gallery import CLIP, INDEX, ROOT
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from matplotlib.figure import Figure
from matplotlib.collections import PolyCollection
from PIL import Image

# 限制并发推理，避免多个请求同时占用大块内存和修改分词器缓存。
inference_lock = Lock()


@asynccontextmanager
async def lifespan(app):
    if not INDEX.exists():
        raise RuntimeError("请先运行 python gallery.py --local")
    app.state.model = CLIP()
    yield


app = FastAPI(title="图文检索", lifespan=lifespan)


@app.get("/")
def home():
    return FileResponse(ROOT / "index.html")


@app.get("/status")
def status():
    with closing(sqlite3.connect(INDEX)) as db:
        total, images, texts = db.execute(
            "SELECT count(*), count(img_feature), count(text_feature) FROM gallery"
        ).fetchone()
    return dict(total=total, images=images, texts=texts)


@app.get("/images/{number}")
def photo(number: int):
    # 只接受行号，文件路径由数据库给出。
    with closing(sqlite3.connect(INDEX)) as db:
        row = db.execute("SELECT image_path FROM gallery WHERE id=?", (number,)).fetchone()
    if not row or not row[0] or not (ROOT / row[0]).is_file():
        raise HTTPException(404, "这张图片尚未入库")
    return FileResponse(ROOT / row[0])


def chart(ids, scores, best):
    """按 CSV 行序画柱子。用一个集合批量绘制，避免创建两万个独立对象。"""
    fig = Figure(figsize=(11, 3.1), dpi=125, layout="constrained")
    ax = fig.subplots()
    x = np.arange(len(scores))
    bars = np.zeros((len(x), 4, 2))
    bars[:, :, 0] = x[:, None] + np.array([-.38, -.38, .38, .38])
    bars[:, 1:3, 1] = scores[:, None]
    ax.add_collection(PolyCollection(bars, facecolors="#90adfc", linewidths=0))
    ax.bar(best, scores[best], width=.76, color="#3257e7", zorder=3)
    # 大图库单柱可能比一个像素更窄，额外标出最高分的位置。
    ax.scatter(best, scores[best], color="#3257e7", s=25, zorder=4)
    ax.set_xlim(-.75, len(x)-.25)
    ax.set_ylim(min(0, float(scores.min()))-.05, max(0, float(scores.max()))+.08)
    ticks = np.unique(np.linspace(0, len(x)-1, min(len(x), 10), dtype=int))
    ax.set_xticks(ticks, [str(ids[i]) for i in ticks])
    ax.set(xlabel="CSV row", ylabel="Cosine similarity")
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#e6eaf4")
    ax.spines[["right", "top", "left"]].set_visible(False)
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def retrieve(model, query, by_text, k):
    # 按原始编号读出稀疏候选集。数组下标和 CSV 行号不一定一致。
    column = "img_feature" if by_text else "text_feature"
    with closing(sqlite3.connect(INDEX)) as db:
        candidates = db.execute(
            f"SELECT id,{column} FROM gallery WHERE {column} IS NOT NULL ORDER BY id"
        ).fetchall()
        if not candidates:
            raise HTTPException(409, "暂无对应的特征，请先完成建库")
        ids, blobs = zip(*candidates)
        matrix = np.frombuffer(b"".join(blobs), dtype="<f4").reshape(len(ids), 512)
        if by_text:
            scores = model.similarity(matrix, query)[:, 0]
        else:
            scores = model.similarity(query, matrix)[0]
        order = model.rank(scores)[:k]
        matches = []
        for pos in order:
            number = ids[pos]
            caption, headline, url, path = db.execute(
                "SELECT caption,headline,url,image_path FROM gallery WHERE id=?", (number,)
            ).fetchone()
            matches.append(dict(id=number, score=float(scores[pos]), url=url,
                                headline=html.unescape(headline), caption=html.unescape(caption),
                                image=f"/images/{number}" if path else None))
    # 小图按 CSV 顺序合并相邻候选，保留每组最高分。展开后仍显示逐条绘制的原图。
    starts = np.arange(0, len(ids), max(1, (len(ids) + 219) // 220))
    overview = dict(peaks=np.maximum.reduceat(scores, starts).tolist(),
                    first=ids[0], last=ids[-1])
    return dict(matches=matches, count=len(ids), overview=overview,
                plot=chart(ids, scores, int(order[0])))


@app.post("/search")
def search(text: str = Form("", max_length=500), image: Optional[UploadFile] = File(None),
           k: int = Form(3, ge=1, le=10)):
    text = text.strip()
    if bool(text) == (image is not None):
        raise HTTPException(400, "请输入文字或上传一张图片，一次只能选择一种")
    model = app.state.model
    with inference_lock:
        if image is None:
            query = model.encode_text(text)
        else:
            # 文件仅在内存中用于推理。限制尺寸和长宽比，避免预处理放大超长图片。
            data = image.file.read(8 * 1024 * 1024 + 1)
            if len(data) > 8 * 1024 * 1024:
                raise HTTPException(413, "图片不能超过 8 MB")
            try:
                with Image.open(io.BytesIO(data)) as im:
                    w, h = im.size
                    if w*h > 24000000 or max(w,h) > 25 * min(w,h):
                        raise ValueError
                    im.verify()
                pixels = model.preprocess_image(io.BytesIO(data))
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                raise HTTPException(400, "图片损坏、尺寸过大或格式不支持")
            query = model.image_encoder(pixels)
        return retrieve(model, query, bool(text), k)
