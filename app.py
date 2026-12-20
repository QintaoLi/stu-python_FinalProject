"""FastAPI 图文检索服务。模型只在启动时加载一次，缓存特征并在数据库更新后重新加载。"""
import base64
import html
import io
import sqlite3
from contextlib import asynccontextmanager, closing
from threading import Lock
from typing import Optional
from time import perf_counter

from features import FeatureStore, combine, rank_scores

from gallery import CLIP, INDEX, ROOT
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from matplotlib.figure import Figure
from matplotlib.collections import PolyCollection
from PIL import Image

# 限制并发推理，避免多个请求同时占用大块内存和修改分词器缓存。
inference_lock = Lock()


# FastAPI 在启动时执行 yield 之前的初始化，关闭时退出 with 并释放数据库连接。
# 所有请求共享同一份模型权重，避免每次搜索都从磁盘加载模型。
@asynccontextmanager
async def lifespan(app):
    if not INDEX.exists():
        raise RuntimeError("请先运行 python gallery.py --local")
    app.state.model = CLIP()
    with closing(FeatureStore(INDEX)) as store:
        store.snapshot()
        app.state.store = store
        yield


app = FastAPI(title="图文检索", lifespan=lifespan)


@app.get("/")
def home():
    return FileResponse(ROOT / "index.html")


@app.get("/status")
def status():
    data = app.state.store.snapshot()
    return dict(total=len(data["images"]), images=int(data["image_mask"].sum()),
                texts=int(data["text_mask"].sum()))


@app.get("/filters")
def filters():
    return app.state.store.options


@app.get("/ui.js")
def ui_script():
    return FileResponse(ROOT / "ui.js", media_type="text/javascript")


@app.get("/images/{number}")
def photo(number: int):
    # 只接受行号，文件路径由数据库给出。
    with closing(sqlite3.connect(INDEX)) as db:
        row = db.execute("SELECT image_path FROM gallery WHERE id=?", (number,)).fetchone()
    if not row or not row[0] or not (ROOT / row[0]).is_file():
        raise HTTPException(404, "这张图片尚未入库")
    return FileResponse(ROOT / row[0])


# ids[i] 是第 i 个候选在 CSV 中的行号，scores[i] 是分数。best 是最高分在候选中的下标。
def chart(ids, scores, best):
    """按 CSV 行序画柱子。用一个集合批量绘制，避免创建两万个独立对象。"""
    fig = Figure(figsize=(11, 3.1), dpi=125, layout="constrained")
    ax = fig.subplots()
    x = np.arange(len(scores))
    # 每根柱子用四个顶点表示。一次交给 Matplotlib 绘制，减少逐条创建图形对象的开销。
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


def upload_vector(model, image):
    """仅在内存中解码用户文件并沿用课程的图片预处理。"""
    raw = image.file.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(413, "图片不能超过 8 MB")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            w, h = im.size
            if w*h > 24000000 or max(w,h) > 25 * min(w,h):
                raise ValueError
            im.verify()
        # verify 后重新从字节流起点读取。上传图和建库图必须使用相同的裁剪与标准化。
        pixels = model.preprocess_image(io.BytesIO(raw))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(400, "图片损坏、尺寸过大或格式不支持")
    return model.image_encoder(pixels)[0]


def encode_query(model, data, mode, text, image, source_id, weight):
    """区分两类查询来源：新输入需要运行编码器，图库中的图片可复用向量。"""
    # inputs 给页面的“计算过程”展示输入形状。编码器保留批次维，单个查询取第 0 行。
    inputs = []
    if mode in ("t2i", "joint"):
        tokens = model.preprocess_text(text)
        text_vector = model.text_encoder(tokens)[0]
        inputs.append(dict(name="文本", shape=list(tokens.shape)))
    if mode != "t2i":
        if source_id is not None:
            image_vector = data["images"][source_id-1]
            inputs.append(dict(name="图库图片向量", shape=[1, 512]))
        else:
            image_vector = upload_vector(model, image)
            inputs.append(dict(name="图片", shape=[1, 3, 224, 224]))
    if mode == "joint":
        try:
            return combine(image_vector, text_vector, weight), inputs
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return (text_vector if mode == "t2i" else image_vector), inputs


def get_matches(store, ids, scores, order):
    # 只读取命中的几条新闻，不再每次把所有向量从 SQLite 复制到内存。
    matches = []
    with closing(sqlite3.connect(INDEX)) as db:
        # 例如筛选后只剩 CSV 第 3、7、9 行，排名首位的下标若为 1，原始行号就是 ids[1] = 7。
        for pos in order:
            number = int(ids[pos])
            caption, headline, url, path = db.execute(
                "SELECT caption,headline,url,image_path FROM gallery WHERE id=?", (number,)
            ).fetchone()
            fields = {k: str(v[number-1]) for k, v in store.fields.items()}
            matches.append(dict(id=number, score=float(scores[pos]), url=url,
                                headline=html.unescape(headline), caption=html.unescape(caption),
                                image=f"/images/{number}" if path else None, **fields))
    return matches


# 检索入口。先校验模式和输入，再筛选候选、编码查询、计算分数，最后返回前 K 条和全体候选的统计。
@app.post("/search")
def search(text: str = Form("", max_length=500), image: Optional[UploadFile] = File(None),
           k: int = Form(3, ge=1, le=10), mode: str = Form("auto"),
           weight: float = Form(.5, ge=0, le=1), source_id: Optional[int] = Form(None, ge=1),
           topic: str = Form(""), section: str = Form(""), year: str = Form("")):
    start = perf_counter()
    text = text.strip()
    has_image = image is not None or source_id is not None
    if source_id is not None and image is not None:
        raise HTTPException(400, "请只选一张图片")
    # 保持原 /search 接口兼容。联合模式必须显式选择。
    if mode == "auto":
        mode = "i2t" if has_image else "t2i"
    # 每个二元组依次表示是否需要文本、是否需要图片。图搜文和图搜图输入相同，候选类型不同。
    expected = {"t2i": (True, False), "i2t": (False, True),
                "i2i": (False, True), "joint": (True, True)}
    if expected.get(mode) != (bool(text), has_image):
        raise HTTPException(400, "请按当前模式提供文字或图片，联合检索需要两者")
    store = app.state.store
    filters = dict(topic=topic, section=section, year=year)
    if any(value and value not in store.options[key] for key, value in filters.items()):
        raise HTTPException(400, "无效的筛选条件")
    with inference_lock:
        timings = {}
        last = start

        # 记录距上一个阶段结束的毫秒数。第一次计时包含请求校验和等待模型锁的时间。
        def mark(label):
            nonlocal last
            now = perf_counter()
            timings[label] = round(1000 * (now-last), 3)
            last = now

        data = store.snapshot()
        # 必须先验证行号，避免在排除查询图时越过掩码边界。
        if source_id is not None and (source_id > len(data["images"])
                                      or not data["image_mask"][source_id-1]):
            raise HTTPException(404, "所选图片尚未入库")
        # 只有图搜文与文本矩阵比较。图库内搜相似图时排除原图，联合检索时保留原图。
        target = "text" if mode == "i2t" else "image"
        ids, matrix = store.candidates(data, target, filters, source_id if mode == "i2i" else None)
        if not len(ids):
            raise HTTPException(409, "没有符合条件的候选，请放宽筛选条件或检查图库")
        mark("等待与筛选")
        query, inputs = encode_query(app.state.model, data, mode, text, image, source_id, weight)
        mark("查询编码")
        # 两侧已归一化，点积就是余弦相似度；保持图像和文本在教师接口中的顺序。
        # query[None] 为单个 512 维向量补回批次轴。两种方向分别从 [1,N] 取行或 [N,1] 取列。
        if mode == "i2t":
            scores = app.state.model.similarity(query[None], matrix)[0]
        else:
            scores = app.state.model.similarity(matrix, query[None])[:, 0]
        mark("相似度计算")
        # 排序只产生下标，原 scores 仍按 CSV 顺序排列，因此下方图表能保留全部候选。
        order = rank_scores(scores, k)
        mark("排序")
        matches = get_matches(store, ids, scores, order)
        # 直方图统计区间频数。缩略图展示连续行的峰值，完整柱状图仍逐条绘制。
        counts, edges = np.histogram(scores, bins=24)
        # 用向上取整的组宽将候选分成至多 220 组。reduceat 从每个起点取到下一组之前。
        starts = np.arange(0, len(ids), max(1, (len(ids) + 219) // 220))
        overview = dict(peaks=np.maximum.reduceat(scores, starts).tolist(),
                        first=int(ids[0]), last=int(ids[-1]))
        stats = dict(inputs=inputs, shape=[1, int(query.size)], norm=float(np.linalg.norm(query)),
                     sample=query[:8].tolist(), target=target, mode=mode,
                     weight=weight if mode == "joint" else None)
        mark("结果与统计")
        plot = chart(ids, scores, int(order[0]))
        mark("绘图")
        stats.update(timings=timings, total_ms=round((last-start)*1000, 3))
        return dict(matches=matches, count=len(ids), overview=overview, plot=plot, stats=stats,
                    histogram=dict(counts=counts.tolist(), edges=edges.tolist()))
