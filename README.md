# Findly · 多模态图文检索

输入英文描述找图片，或上传图片查找新闻原文。项目沿用课程的 NumPy 版 OpenCLIP ViT-B-32，使用 FastAPI、SQLite 和 Matplotlib，在本地 CPU 上运行。

## 已有图库，直接启动

在项目根目录打开 Windows PowerShell。已安装依赖且已有 `gallery/index.db` 时，只需运行下列命令。

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。首页会自动搜索 `a lake in the mountains`，默认展示前 5 条。点击顶部“推荐”可以试用冲浪、熊猫等示例。按 Ctrl+C 停止服务。更新代码后请重启服务并按 Ctrl+F5 刷新网页。

## 首次安装

推荐 Python 3.11～3.13。将老师提供的完整图文权重 `openclip.npz` 放在 `app.py` 旁边，保留 `data.csv`、`demo_data/` 及项目其余文件。源码压缩包未包含权重、完整图片和本机数据库。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe gallery.py --local
.\.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

首次使用 `--local` 会导入全部 20,000 条记录，只编码本地已有的图文对。只带课程演示数据时可检索 10 条。macOS / Linux 用 `python3` 创建环境，其余命令把 `.\.venv\Scripts\python.exe` 换成 `.venv/bin/python`。

## 建立完整图库

如果已有 20,000 条图文向量，可跳过本节。否则在项目根目录另开终端运行：

```powershell
.\.venv\Scripts\python.exe gallery.py
.\.venv\Scripts\python.exe gallery.py --status
```

程序按原 CSV 下载图片并分批编码，可能需要数小时。中断后重新运行第一条命令即可续建。请勿同时运行两个建库任务。文本和图像向量数都达到 20,000 时完成。服务检测到数据库提交后会刷新缓存。

- **有原图包**　按 CSV 的 `image_path` 将图片放入 `raw/images/`，执行 `gallery.py --local`。保持原文件名。
- **下载失败**　检查 `gallery/errors.log`。连续失败 10 次后本轮暂停联网，继续处理文本及本地图片。用 `.\.venv\Scripts\python.exe download_images.py --check` 试下载一张缺失原图。去掉 `--check` 可批量下载，之后运行 `gallery.py --local`。
- **图片版本**　程序检查图片能否解码，并把 SHA-256 与 CSV 不一致的记录写入 `gallery/hash_mismatch.log`，仍会使用可解码的文件。若需严格复现相同字节，请使用同一份原图和权重。手动替换已编码图片或权重后，先停服并备份移走 `gallery/index.db`，再重新建库。

## 怎样使用

点击下方缩略图、主图旁的箭头或按键盘左右键切换结果。小屏幕可以横向滑动缩略图。点击主图空白处或“详情”查看完整图片和图注，点击新闻标题打开原文。

| 模式 | 操作 |
| --- | --- |
| 以文搜图 | 输入英文短语，例如 `a panda`，按回车或点击“检索”。 |
| 以图搜文 | 选择、拖入或粘贴 JPG、PNG、WebP 图片（最大 8 MB），检索已有的图注和标题。 |
| 以图搜图 | 上传照片，或点击当前结果的“搜相似”。从图库发起时自动排除原图。 |
| 图文联合 | 上传图片或在详情里点击“用这张图联合检索”，输入英文描述，调整图片权重后检索。0% 只看文字，100% 只看图片。 |

选好主题、栏目或年份后点击“应用筛选”。右侧数字可切换前 1、3、5、10 条。顶部“导出”保存本次排名为 CSV。“历史”只在当前浏览器保留最多 8 条手动文搜图记录，可清空。

点击“相似度分布”查看按 CSV 行号排列的完整柱状图、前 K 名分数、分数直方图、耗时和计算过程。小图按相邻行分组取峰值，展开的 Matplotlib 图为每个候选绘制一根柱。图表可下载为 PNG。

## 测试与评测

```powershell
.\.venv\Scripts\python.exe test.py --check
.\.venv\Scripts\python.exe test_web.py
.\.venv\Scripts\python.exe evaluate.py
```

前两项应分别显示 `10/10` 和 `OK`。第三项从已有双向特征中按固定种子 42 取样，默认测试不超过可用规模的 100、1,000、5,000、10,000 条及全部配对。结果保存在 `results/evaluation.csv`，再次运行会覆盖。只测完整图库可使用 `evaluate.py --sizes 20000`。

**本次本地图文配对评测**　20,000 张图片路径均有效，10 张与 CSV 的 SHA-256 一致，19,990 张文件字节不同。以下指标只反映当前图库的原配对检索表现。图片与文本分别作为查询，另一侧全部向量作为候选。同一 CSV 行为正确配对，分数相同按行号升序。

| 方向 | R@1 | R@3 | R@5 | R@10 | MRR | 平均名次 | 中位名次 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 文搜图 T2I | 81.625% | 95.675% | 98.150% | 99.470% | 0.888616 | 1.5321 | 1 |
| 图搜文 I2T | 83.900% | 96.880% | 98.765% | 99.675% | 0.904745 | 1.3829 | 1 |

R@K 表示正确配对进入前 K 名的比例，MRR 是正确配对名次倒数的平均值。`match_sort_ms` 是缓存预热后最多 100 条逐次查询的平均匹配和排序耗时，不含编码、绘图或网络传输。网页“耗时分析”另外统计服务端各阶段。

## 第一次读代码

建议从一次 `a panda` 查询开始，按下表追踪文字如何变成排序后的图片。

| 步骤 | 从哪里看 | 重点 |
| --- | --- | --- |
| 准备图库 | `gallery.py` 的 `build`、`features.py` 的 `_load` | 图像和文本向量按 CSV 行号存入 SQLite，载入时跳过缺失特征。 |
| 提交搜索 | `index.html` 的 `search-form`、`ui.js` 的 `form.onsubmit` | 界面把查询和筛选条件发送给 `/search`。 |
| 编码与排名 | `app.py` 的 `search`、`encode_query`，以及 `clip.py` 的 `similarity` | 查询向量与每个候选做点积，再将排名下标映射回 CSV 行号。 |
| 显示结果 | `ui.js` 的 `renderGallery`、`selectMatch` 和 `selectTab` | 切换缩略图或图表时复用本次结果。 |
| 验证效果 | `test_web.py` 和 `evaluate.py` | 前者验证接口逻辑，后者计算真实配对名次与指标。 |

## 实现要点

- 图像分成 49 个图块，加上 CLS 后进入 12 层 Transformer。文本按图注加标题编码为 77 个位置，取因果 Transformer 的 EOT 向量。
- 两侧投影到 512 维并归一化。联合检索将图片与文字向量加权求和后再次归一化，按余弦相似度降序返回。
- `features.py` 缓存按 CSV 行号对齐的矩阵，排除未编码记录。若结果错位，先运行教师测试，再核对行号与图片。课件第 8 条熊猫案例对应完整版 CSV 第 18,012 条数据。
