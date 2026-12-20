"""图文特征读取和检索。始终按原 CSV 的行号对齐，支持尚未完成的图库。"""
import sqlite3
from contextlib import closing
from threading import Lock

from gallery import INDEX, records
import numpy as np


class FeatureStore:
    """服务和评测共用。仅缓存向量及检索所需字段，不缓存图片文件。"""

    def __init__(self, path=INDEX):
        self.path = path
        self.lock = Lock()
        rows = records()
        self.keys = [r["article_id"] for r in rows]
        # 三个数组都按 CSV 原始顺序排列，因此同一个布尔掩码可同时筛选字段和向量。
        self.fields = {
            "topic": np.array([r["topic"] for r in rows]),
            "section": np.array([r["section"] for r in rows]),
            "year": np.array([r["published_at"][:4] or "未知" for r in rows]),
        }
        self.options = {name: sorted(set(values.tolist())) for name, values in self.fields.items()}
        self.version = None
        self.connection = None
        self.identity = None

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def snapshot(self):
        # data_version 必须在同一连接上比较。串行检查版本，已发布的数组只读。
        with self.lock:
            stat = self.path.stat()
            # 文件被替换时重新连接。文件未替换时，再用下面的 data_version 判断是否有新增提交。
            identity = (stat.st_dev, stat.st_ino)
            if self.connection is None or self.identity != identity:
                self.close()
                self.connection = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                                                  check_same_thread=False, timeout=10)
                self.identity = identity
                self.version = None
            db = self.connection
            version = db.execute("PRAGMA data_version").fetchone()[0]
            if version != self.version:
                self.data = self._load(db)
                self.version = version
            return self.data

    def _load(self, db):
        n = len(self.keys)
        # 第 i 行预留给第 i+1 条数据。图像与文本各占一个 [记录数, 512] 的矩阵。
        images = np.zeros((n, 512), dtype=np.float32)
        texts = np.zeros_like(images)
        has_image = np.zeros(n, dtype=bool)
        has_text = np.zeros_like(has_image)
        # 逐行填入连续矩阵，缺失特征通过掩码排除，避免零分向量混入排序。
        sql = "SELECT id,article_id,img_feature,text_feature FROM gallery ORDER BY id"
        count = 0
        with closing(db.execute(sql)) as cursor:
            for count, (number, key, img, txt) in enumerate(cursor, 1):
                i = number - 1
                if number != count or i >= n or key != self.keys[i]:
                    raise ValueError("索引编号与 data.csv 不匹配，请检查图库来源。")
                for matrix, mask, blob in ((images, has_image, img), (texts, has_text, txt)):
                    if blob is not None:
                        # 建库时每个数按小端 float32 保存，512 维对应 2048 字节。读取时类型要一致。
                        if len(blob) != 512 * 4:
                            raise ValueError(f"第 {number} 行向量长度异常")
                        matrix[i] = np.frombuffer(blob, dtype="<f4")
                        mask[i] = True
        if count != n:
            raise ValueError("索引记录不完整，请检查 data.csv 与数据库。")
        for matrix, mask in ((images, has_image), (texts, has_text)):
            # 只有长度为 1 的向量，才能直接用点积计算余弦相似度。只检查已编码的行。
            norms = np.linalg.norm(matrix, axis=1)
            if not np.allclose(norms[mask], 1, atol=1e-4):
                raise ValueError("请检查数据库中非单位向量或非有限数值")
            matrix.flags.writeable = mask.flags.writeable = False
        return {"images": images, "texts": texts, "image_mask": has_image, "text_mask": has_text}

    def candidates(self, data, target, filters, exclude=None):
        # 每次查询在副本上做交集，避免本次筛选条件改变下一次查询的候选范围。
        mask = data[target + "_mask"].copy()
        for key, value in filters.items():
            if value:
                mask &= self.fields[key] == value
        if exclude is not None:
            mask[exclude-1] = False
        # 全库时复用矩阵，筛选后只对命中的行计算相似度。
        indices = np.flatnonzero(mask)
        matrix = data[target + "s"]
        # 返回值按位置一一对应。ids 从 1 开始，可直接用于 SQLite 查询，矩阵下标从 0 开始。
        return indices + 1, matrix if mask.all() else matrix[indices]


def combine(image, text, weight):
    """对两个单位向量加权后再次归一化。端点保持原始向量。"""
    if weight == 0:
        return text
    if weight == 1:
        return image
    # 例如图片权重 0.35 表示图片占 35%，文本占 65%。加权后长度通常变化，必须重新归一化。
    query = weight * image + (1.0 - weight) * text
    length = np.linalg.norm(query)
    # 方向相反的向量可能互相抵消。接近零时无法确定方向，交由页面提示调整权重。
    if length < 1e-12:
        raise ValueError("融合结果为零，请调整权重")
    return query / length


def rank_scores(scores, k):
    """向量化稳定排序，分数相同时优先原 CSV 中靠前的记录。"""
    return np.argsort(-scores, kind="stable")[:k]
