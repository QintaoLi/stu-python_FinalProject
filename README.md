# 新闻图文检索

输入英文找新闻图片，或上传图片查找已有的英文说明和标题。网页显示相似度最高的结果，并按原 CSV 行号绘制柱状图。

## 1. 先运行网页

推荐 Python 3.11～3.13。保留老师发的 `openclip.npz`、`data.csv` 和 `demo_data`，在本文件所在目录打开 Windows PowerShell，依次执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe gallery.py --local
.\.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

浏览器打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。输入 `a panda`，或切换到“以图搜文”，上传 `demo_data/images` 中的一张图片。按 Ctrl+C 停止服务。下次只需执行最后一条命令。

macOS / Linux 将首行的 `python` 换成 `python3`，其余命令中的 `.\.venv\Scripts\python.exe` 换成 `.venv/bin/python`。

## 2. 建立 20,000 条记录的完整图库

老师的 `data.csv` 有 20,000 条记录，随包只有 10 张原图。上面的 `--local` 导入全部记录，只编码本地已有的图文对。在项目目录另开一个终端，执行：

```powershell
.\.venv\Scripts\python.exe gallery.py
```

程序按 CSV 顺序下载原图、核对 SHA-256，并用 NumPy 计算图文向量。已有原图可按 CSV 的 `image_path` 放入 `raw/images/`。建库可能需要数小时，每批自动保存到 `gallery/index.db`。中断后重跑同一命令即可续建。不要同时启动两个建库任务。

只有**文本向量和图像向量均为 20,000** 才算完整。网页右上角显示实际可检索数。连续失败 10 次会暂停本轮下载，继续处理文本和本地图片。查看 `gallery/errors.log`，恢复网络或补齐原图后重跑。缺失图片不会被其他图片替代。

### 如果原图下载失败

在电脑本机 PowerShell 中先测试一张缺失的原图。看到“SHA-256 校验通过”后再执行第二条。下载脚本只保存原图，可与已经暂停联网的文本建库任务同时运行。

```powershell
.\.venv\Scripts\python.exe download_images.py --check
.\.venv\Scripts\python.exe download_images.py
```

按 Ctrl+C 可暂停，重跑会复用已下载图片。下载完成且原来的建库任务结束后，执行 `.\.venv\Scripts\python.exe gallery.py --local` 补算图片向量。若显示 `11001`，请先检查本机网络和域名解析。若原图持续无法访问，可向老师索取原图包，按原文件名放入 `raw/images/`。

## 3. 检查结果

```powershell
.\.venv\Scripts\python.exe gallery.py --status
.\.venv\Scripts\python.exe test.py --check
.\.venv\Scripts\python.exe test_web.py
```

教师测试应显示 `10/10`，网页接口测试应显示 `OK`。10 个精选案例只用于核对实现，不能代表全库准确率。

## 检索原理

- 图像从 224×224 切成 49 个图块，加入 CLS 后经 12 层 Transformer 取 CLS 向量。文本按图片说明加标题编码为 77 个位置，经 12 层因果 Transformer 取 EOT 向量。说明为空时仅用标题。
- 两种向量都投影到 512 维并归一化，点积即余弦相似度。排名时保留原 CSV 行号，分数相同则按行号先后返回。图搜文直接取回原文。
- 排查结果错位时，先用教师测试检查向量，再核对 CSV 行号和图片哈希。课件的第 8 条熊猫记录在完整 CSV 中是第 18012 条数据，两个编号对应不同的候选集。
