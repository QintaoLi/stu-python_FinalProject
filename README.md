# Findly · 新闻图文检索

Findly 可以用一句英文描述查找新闻图片，也可以用一张照片找回相关报道。项目使用老师提供的 20,000 条新闻记录，支持在本地用 CPU 运行。

**[打开在线演示](http://134.175.132.88:8080)** · [首次安装](#首次安装) · [再次启动](#再次启动) · [建立完整图库](#建立完整图库)

## 先试一次搜索

打开在线演示，无需安装软件。选择 **以文搜图**，输入 `a panda`，点击 **检索**。点击下方缩略图切换结果，点击 **详情** 查看大图和图注，点击新闻标题打开原文。

| 想做什么 | 怎么操作 |
| --- | --- |
| 用文字找图 | 选择 **以文搜图**，输入英文描述，例如 `snowy mountains`。 |
| 用照片找报道 | 选择 **以图搜文**，上传、拖入或粘贴照片，点击 **检索**。 |
| 找相似图片 | 点击结果上的 **搜相似**，也可以选择 **以图搜图** 上传自己的图片。 |
| 同时用图片和文字搜索 | 在详情中点 **用这张图联合检索**，补充英文描述并调整权重。图片权重越高，结果越偏向参考图。 |

支持 JPG、PNG 和 WebP，单张不超过 8 MB。结果按相似度从高到低排列，分数越高表示越接近查询内容。可按主题、栏目和年份筛选，点击 **相似度分布** 查看图表，点击顶部 **导出** 保存排名。

## 首次安装

以下步骤适用于 Windows。**只想在线体验的用户可以跳过后面的内容。**

### 1. 准备项目和模型

1. 安装 [Python](https://www.python.org/downloads/)（推荐 3.11～3.13）。安装时勾选 **Add Python to PATH**。
2. 打开 [GitHub 仓库](https://github.com/QintaoLi/stu-python_FinalProject)，选择 **Code → Download ZIP** 并解压。已有项目文件可跳过这一步。
3. 将老师提供的模型权重 `openclip.npz` 放到与 `app.py` 相同的文件夹。**GitHub 仓库不包含这个文件，本地检索需要它。**
4. 打开这个文件夹，在资源管理器地址栏输入 `powershell` 并按回车。后续命令都在这里执行。

### 2. 安装依赖

逐行运行下面两条命令。第一条为项目创建独立的 Python 环境，第二条安装所需的软件包。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. 准备演示图库

```powershell
.\.venv\Scripts\python.exe gallery.py --local
```

程序会自动创建数据库。**首次使用仓库自带的图片时，看到“总记录 20000，文本向量 10，图像向量 10”是正常的。** 20,000 是新闻记录总数，10 是已经可以搜索的图文对数。先用这 10 对跑通流程即可。

### 4. 启动网页

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

看到 `Application startup complete` 后，保持窗口打开，用浏览器访问 [http://127.0.0.1:8000](http://127.0.0.1:8000)。首页会自动搜索山间湖泊。看到图片和相似度分数，就说明运行成功。

## 再次启动

在项目文件夹打开 PowerShell，**只运行下面这一条命令**，无需重复安装或建库。

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

打开 [本地网页](http://127.0.0.1:8000)。结束使用时，在 PowerShell 中按 **Ctrl+C** 停止服务。

## 建立完整图库

需要复现完整的 20,000 条检索结果时，再进行这一步。先在项目文件夹另开一个 PowerShell 窗口，查看当前进度。

```powershell
.\.venv\Scripts\python.exe gallery.py --status
```

根据当前情况选择一种操作。

| 当前情况 | 下一步 |
| --- | --- |
| 文本向量和图像向量均为 20,000，原图也在本地 | 图库已就绪，直接启动网页。 |
| 已有老师提供的原图 | 将图片放入 `raw/images/`，保留原文件名，再运行第 3 步的 `gallery.py --local` 命令。 |
| 没有完整原图 | 运行下方命令，尝试从数据表中的地址下载并处理图片。 |

```powershell
.\.venv\Scripts\python.exe gallery.py
```

完整建库可能需要数小时。中断后可重新执行同一命令继续，避免同时运行多个建库任务。完成后再次运行进度查询，确认两种向量数都达到 20,000。

## 常见问题

| 遇到的问题 | 解决方法 |
| --- | --- |
| 找不到 `python` | 尝试用 `py -m venv .venv` 创建环境。如果仍然失败，检查 Python 是否已安装。 |
| 找不到 `app.py` 或 `requirements.txt` | 确认当前文件夹里能看到这两个文件，再从地址栏打开 PowerShell。 |
| 提示缺少 `openclip.npz` | 检查文件名及存放位置，保留原始 `.npz` 文件，无需解压。 |
| 网页打不开 | 确认启动窗口仍在运行。若 8000 端口已被占用，将启动命令和浏览器地址中的 8000 都改成 8001。 |
| 图片下载失败 | 查看 `gallery/errors.log`。原图服务器无法访问时，先用演示图库，或获取原图包后离线建库。 |

<details>
<summary>macOS / Linux 安装与启动</summary>

同样先把 `openclip.npz` 放在 `app.py` 旁边，在项目目录中执行以下命令。以后只需运行最后一条。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python gallery.py --local
.venv/bin/python -m uvicorn app:app --port 8000
```

浏览器访问 [本地网页](http://127.0.0.1:8000)。其余命令把 Windows 的 `.\.venv\Scripts\python.exe` 换成 `.venv/bin/python` 即可。

</details>

<details>
<summary>如何运行测试和复现实验结果</summary>

完成首次安装和演示建库后，在项目目录运行以下命令。第一项检查老师提供的 10 个样例，第二项检查网页接口和特征处理，预期分别显示 `10/10` 和 `OK`。

```powershell
.\.venv\Scripts\python.exe test.py --check
.\.venv\Scripts\python.exe test_web.py
```

完整图库准备好后，运行以下命令评测 20,000 对图文。

```powershell
.\.venv\Scripts\python.exe evaluate.py --sizes 20000
```

结果写入 `results/evaluation.csv`，重复运行会覆盖旧结果。去掉 `--sizes 20000` 可按固定随机种子 42 评测不同规模的图库。

| 本地完整图库 | R@1 | R@3 | R@5 | R@10 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: |
| 以文搜图 | 81.625% | 95.675% | 98.150% | 99.470% | 0.888616 |
| 以图搜文 | 83.900% | 96.880% | 98.765% | 99.675% | 0.904745 |

评测把同一条新闻中的图片和文字视为正确配对。R@5 表示正确配对排进前 5 名的比例，MRR 是正确配对名次倒数的平均值。这些数字来自本地图库，原图版本不同可能影响结果。

</details>

<details>
<summary>第一次读代码，从哪里开始</summary>

以搜索 `a panda` 为例，按下面的顺序阅读。

1. `index.html` 和 `ui.js` 接收输入，把文字和筛选条件发送给 `/search`。
2. `app.py` 处理请求，调用 `features.py` 从图库中选出候选图片。
3. `text_encoder.py` 把文字转换成 512 维向量。`clip.py` 计算它与各图片向量的余弦相似度，`features.py` 按分数排序。
4. `ui.js` 的 `renderGallery` 显示结果，`selectMatch` 切换主图。

要了解图片向量是怎么来的，查看 `gallery.py` 和 `image_encoder.py`。建库时，程序用 NumPy 实现的 OpenCLIP ViT-B-32 提取特征并存入 SQLite。搜索时直接读取已有特征，无需重新处理每张图片。

</details>
