"""独立评测本地图库，不改变教师测试或现有特征。"""
import argparse
import csv
from contextlib import closing
from time import perf_counter

from features import FeatureStore, rank_scores
from gallery import ROOT
import numpy as np


def paired_ranks(queries, candidates, batch=256):
    """分块算准确名次，避免创建 20,000 × 20,000 的完整分数矩阵。"""
    ranks = np.empty(len(queries), dtype=np.int64)
    cols = np.arange(len(candidates))
    for start in range(0, len(queries), batch):
        stop = min(start + batch, len(queries))
        # 图文矩阵使用相同的行顺序。当前批次第 j 条查询的正确候选位于全库第 start+j 个位置。
        correct = cols[start:stop]
        scores = queries[start:stop] @ candidates.T
        # 取出每条查询自己的配对分数，保留 [批量,1] 形状，方便与每行的所有候选比较。
        target = scores[np.arange(stop-start), correct, None]
        # 真实配对在对角线上。分数并列时，CSV 行号更小的候选先出现。
        ahead = (scores > target) | ((scores == target) & (cols < correct[:, None]))
        # 排在正确答案前面的候选数加 1 就是名次，无需对每一行完整排序。
        ranks[start:stop] = 1 + ahead.sum(axis=1)
    return ranks


def metrics(queries, candidates):
    # R@K 统计正确答案进入前 K 名的比例。MRR 先对每条名次取倒数再平均，第一名贡献 1，第二名贡献 0.5。
    ranks = paired_ranks(queries, candidates)
    # 单独计时，模拟网页的逐条查询。预热后最多取 100 条，不含编码和绘图。
    sample = np.linspace(0, len(queries)-1, min(100, len(queries)), dtype=int)
    rank_scores(candidates @ queries[0], 10)
    start = perf_counter()
    for i in sample:
        rank_scores(candidates @ queries[i], 10)
    elapsed = (perf_counter() - start) * 1000 / len(sample)
    return {
        **{f"R@{k}_pct": round(100 * int((ranks <= k).sum()) / len(ranks), 4)
           for k in (1, 3, 5, 10)},
        "MRR": round(float(np.mean(1 / ranks)), 6),
        "mean_rank": round(float(ranks.mean()), 4),
        "median_rank": float(np.median(ranks)),
        "match_sort_ms": round(elapsed, 4),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", help="指定图库规模，例如 100 1000")
    args = parser.parse_args()
    with closing(FeatureStore()) as store:
        data = store.snapshot()
    # 只对图像、文本特征都存在的行评测，保证每次查询在另一侧都有正确答案。
    paired = np.flatnonzero(data["image_mask"] & data["text_mask"])
    n = len(paired)
    if not n:
        parser.error("请先在本地建立图文索引")
    sizes = sorted(set(args.sizes or [s for s in (100, 1000, 5000, 10000) if s < n] + [n]))
    if sizes[0] < 1 or sizes[-1] > n:
        parser.error(f"可评测的完整配对共 {n} 条，规模应在 1 到 {n} 之间")
    # 固定种子抽嵌套子集，再恢复 CSV 行序，避免直接取前 N 条的类别偏差。
    shuffled = np.random.default_rng(42).permutation(paired)
    results = []
    for size in sizes:
        ids = np.sort(shuffled[:size])
        images, texts = data["images"][ids], data["texts"][ids]
        # 交换两侧矩阵即可评测两个方向。T2I 是以文搜图，I2T 是以图搜文。
        for name, query, target in (("T2I", texts, images), ("I2T", images, texts)):
            result = dict(size=size, direction=name, **metrics(query, target))
            results.append(result)
            print(result, flush=True)
    path = ROOT / "results" / "evaluation.csv"
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print("已保存", path)


if __name__ == "__main__":
    main()
