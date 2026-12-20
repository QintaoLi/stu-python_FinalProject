"""从课程 CSV 获取原图。只写图片和下载日志，可与文本编码并行运行。"""
import argparse
import time
from http.client import HTTPException
from urllib.error import HTTPError

from PIL import Image

from gallery import CACHE, ROOT, image_file, records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只测试第一张缺失的原图")
    args = parser.parse_args()
    rows = records()
    CACHE.mkdir(exist_ok=True)
    log = CACHE / "downloads.log"
    # ready 统计通过解码的文件总数，downloaded 只统计本次新增，streak 用于判断是否暂停下载。
    ready = streak = downloaded = 0
    # 先找缺失的图片，防止用本地演示图得出网络正常的结论。
    existing = {p.name for folder in (ROOT / "raw/images", ROOT / "demo_data/images")
                for p in folder.glob("*.jpg")}
    with log.open("a", encoding="utf-8") as errors:
        for i, row in enumerate(rows, 1):
            local = row["image_path"].split("/")[-1] in existing
            if args.check and local:
                continue
            try:
                # 与建库共用解码检查，哈希差异单独记录。
                path = image_file(row, download=True)
            except (OSError, HTTPException, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
                message = f"第 {i} 行 {row['article_id']}：{exc}"
                print(message, flush=True)
                print(message, file=errors, flush=True)
                streak += 1
                # 429 表示服务端要求降低请求频率。立即停止，保留已下载的文件供下次复用。
                if args.check or streak >= 10 or (isinstance(exc, HTTPError) and exc.code == 429):
                    raise SystemExit("下载已暂停。请检查网络、原图访问权限或下载日志 gallery/downloads.log。")
                time.sleep(1)
                continue
            if args.check:
                print(f"下载成功，图片解码通过：{path}")
                print("如有 SHA-256 差异，详见 gallery/hash_mismatch.log。")
                return
            ready += 1
            if not local:
                downloaded += 1
                streak = 0
                time.sleep(0.25)
            if ready % 100 == 0 or downloaded == 1 and not local:
                print(f"已验证 {ready}/{len(rows)} 张，本次新增 {downloaded} 张", flush=True)
    if args.check:
        print("所有图片文件都已存在，未发起网络请求。")
    elif ready < len(rows):
        raise SystemExit(f"已验证 {ready} 张，其余请查看 gallery/downloads.log 后重试。")
    else:
        print("全部图片解码通过。若建库任务仍在运行，请等它结束再执行 python gallery.py --local。")


if __name__ == "__main__":
    main()
