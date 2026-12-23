# Open Motion Studio

用文字、图片或 SVG 制作动画，管理成片和精修单个镜头。自动骨骼支持本机推理和可选的 API 识别。

按 [README](README.md) 配置 Motion v1。下列命令从 Studio 根目录执行，默认示例使用同级的 `unlimited-motion-core`。

## 本地数据与执行范围

工作台只监听回环地址。常规生成在独立的 Node 子进程执行模型给出的镜头代码，并限制文件读写、子进程及执行时间。建议使用最新 Node.js 24 LTS 或更新版本。macOS 还使用系统沙箱限制镜头子进程写文件和联网。浏览器渲染页阻止外部资源。各平台隔离能力有差异，处理不可信项目请使用独立低权限环境，不要将工作台端口转发至公网。

常规生成和 SVG 表单将图片草稿保存在当前浏览器，点击「移除图片并清除草稿」可移除该副本。任务素材和输出在本机 `~/.unlimited-studio/generation/`。从队列移除记录会保留文件，删除视频可撤销。彻底清理时请先停止任务，再删除对应的本机任务目录及不需要的矢量缓存。项目和模型的许可范围见 [第三方说明](THIRD_PARTY_NOTICES.md)。

## 本机启动

建议使用 Python 3.12、Node.js 24、FFmpeg、FFprobe 和 Chrome 或 Chromium。浏览器装在其他位置时，用环境变量 `OPEN_MOTION_CHROME` 指定可执行文件。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
chmod 600 .env
./scripts/studio
```

也可以在仓库根目录执行 `python studio.py`。两个命令启动同一服务，任选一个即可。默认端口为 7816，仅限本机访问。指定其他端口可使用 `./scripts/studio --port 8766`。

| 页面 | 用途 |
| --- | --- |
| [新建生成](http://127.0.0.1:7816/) | 常规生成、SVG 动效、图片创意动画和任务队列 |
| [作品库](http://127.0.0.1:7816/library) | 浏览成片、修改单个镜头 |
| [自动骨骼](http://127.0.0.1:7816/rig) | 默认本地识别，也可以选择 API 并单次授权 |
| [剪辑台](http://127.0.0.1:7816/editor) | 角色、表演、时间线和多镜导出 |

## 常规生成与图片创意动画

常规生成的「编导模型」可选 GPT-6.3 Astra（OpenRouter，默认）或 DeepSeek Flash（官方 API）。在 Studio 根目录的 `.env` 中填写对应的 `OPENROUTER_API_KEY` 或 `DEEPSEEK_API_KEY`，重启工作台并刷新页面。也可以在启动前设置同名环境变量。切换模型要新建任务，断点续跑保留原模型。

用「照片像素」示例时，上传照片，选「保留原图 · 本地运镜」、4 个分镜和默认的 Edge-TTS 晓伊。选 DeepSeek 时，只有缩略图和编导文字交给 DeepSeek，原图在本机合成。图片创意动画仍使用 OpenRouter。

常规生成可独立选择带图策略和配音。默认使用 Edge-TTS 晓伊，也可以选择 MiniMax speech-2.8-hd。两者都需要联网和单次授权，只有 MiniMax 需要配音密钥 `MINIMAX_API_KEY`。自动步态另需安装姿态权重。

| 选择 | 会发送给云端的内容 |
| --- | --- |
| 常规生成，保留原图和 Edge-TTS | 所选编导服务接收主题和参考图缩略图，Microsoft 接收旁白和语音参数，原图在本机运镜 |
| 常规生成，插画去背转 SVG 和 Edge-TTS | 编导服务接收主题，OpenRouter 接收插画提示词和图片，千帆接收去背插画，Microsoft 接收旁白和语音参数 |
| 图片创意动画与 Q 版人像 | OpenRouter 接收规范化参考图和创意描述或造型要求 |

缺少所选服务的配置时，表单会列出变量名。提交时先检查配置，再逐项确认发送内容。缺少配置或取消授权都不会创建任务。旧版成片可继续播放。使用旧版 Mac 语音的云端任务可点击「用 Edge-TTS 续跑」，重新确认发送旁白后才会切换。旧版本地编导任务仍需重新创建。详见[模型与发送范围](docs/models.md#常规生成的组合与授权)。

## SVG 动效

进入[SVG 动效](http://127.0.0.1:7816/create?mode=svg)，默认使用基础模式。上传一张单主体 SVG，选择主体类型、预设动作和时长，即可在本机导出。基础模式使用 Unlimited Motion 的轮廓绑定、骨骼求解和关键帧。已有 SVG 无需模型权重和 API Key。

| 动效编排 | 适合的任务 |
| --- | --- |
| 基础模式 | 动物小跳、人物挥手、器物摇摆等预设动作 |
| 本地 AI · Qwen3-VL | 用自然语言编排，按需选择图层识别和驱动方式 |
| 云端 AI · GPT-6.3 Astra | 使用 OpenRouter 编排，需设置 `OPENROUTER_API_KEY` |
| 云端 AI · DeepSeek Flash | 直连官方 API 编写单主体动作脚本，需设置 `DEEPSEEK_API_KEY` |

PNG 和 JPG 需要先转换为 SVG。选择本地 MLX Q8 并关闭插画预处理，可以用动物照片在本机生成「小跳后落地」，无需 Qwen。多物品可用本地 Qwen3-VL 或云端 GPT 编排。单主体还可选择原版 Agent Skill。云端转换、预处理或识别仍会逐项提示授权。

### 原版 Agent Skill

1. 在「SVG 动效 → 动效编排」选择 Qwen3-VL、GPT 或 DeepSeek。单主体默认使用「原版 Agent Skill」。导入已有 SVG，或单独选择图片转 SVG 的方式。想全程在本机运行，请选 Qwen3-VL、已有 SVG 或 MLX Q8，并关闭插画预处理。
2. 填写动作描述、画幅和时长，按需选择声音和背景。内置场景由模型编排，柔光棚拍、深色和山景由工作台指定。这四项导出 MP4。透明背景导出静音 WebM，加入剪辑台后仍能调整动作，工程导出 MP4 时合成深色背景，源文件保留透明通道。模型按照 Motion 的 `SKILL.md`、`docs/format.md` 和示例生成 `take.json`。Studio 负责校验并调用本机 Motion 引擎。无需额外的编导命令行客户端或账号登录。
3. 云端编排会单独确认动作描述、时长、画幅、主体类型和关节名称等文字参数。这个步骤不会发送图片或 SVG。脚本校验失败时会把校验原因和失败脚本发回原模型，最多自动返修一次，云端可能额外计费。使用在线插画或转换时会另行确认图片的发送范围。
4. 在任务队列查看动作、骨骼和构图抽帧。可以下载并修改 `rig.json` 或 `take.json`，上传后重新检查，此操作只在本机执行。也可以提交文字意见，沿用该任务原先的模型。云端返修会重新确认发送当前动作脚本、原描述和修改意见。
5. 确认当前版本后导出，也可在首次提交时选择「直接出片」。成片加入剪辑台后仍可调节动作幅度、速度和机位。

正面全身人物建议分别命名脸、后发、衣服、手和腿的图层，例如 `face`、`back-hair`、`jacket`、`hands` 和 `legs`。后发低于下巴时，工作台可建立后发和两侧发梢关节。检查片中请核对手腕、发根和鞋底。只有轮廓的 SVG 无法保证头发能单独活动。

多物品选择 Qwen3-VL 或 GPT，再选择「多物品」。单主体也可切换到原生图层、骨骼点或双路对比，继续独立选择图层识别方式。DeepSeek 只用于原版 Skill 的文字编排。

### 本地 AI

本地 SVG 可离线运行，无需云端密钥。Apple Silicon 建议使用 macOS 15 或更新版本和 Python 3.12。在已激活的项目虚拟环境中，按需安装本地识别和编排所用的 Qwen3-VL（约 3.33 GB）以及图片转 SVG 所用的 MLX Q8（约 3.56 GB 及独立推理环境）。

```sh
brew install llama.cpp
python -m studio_app.local_model
(cd "${UNLIMITED_MOTION_ROOT:-../unlimited-motion-core}" && python -m motion.metal)
```

安装两个模型后，选择「本地 AI · Qwen3-VL」和「Unlimited-SVG · 本地 MLX Q8」，关闭插画预处理，图层识别选择本地 Qwen3-VL。已有分层 SVG 可以直接导入并选择「读取已有图层」。图层驱动、骨骼驱动和双路对比共用这些选项。多物品使用独立图层。

工作台按步骤列出云端服务并检查所需配置。模型未安装或回执不匹配时会停止。详见[模型与发送范围](docs/models.md#svg-与图片处理)。

## 服务配置

SVG 可单独选择云端转换、识别或编排。仅使用千帆转换时只需 `QIANFAN_API_KEY`。自动骨骼可以只用本机模型，需要另行准备权重。详见[模型与本地推理](docs/models.md)。密钥只写在根目录的 `.env` 或进程环境中，修改后重启工作台。

## 目录

| 路径 | 用途 |
| --- | --- |
| `studio_app/` | HTTP 服务、任务队列、模型调用和创作流程，界面位于 `static/` |
| Motion 的 `motion/` | SVG 处理、角色与骨骼、动作求解、合成和音效，内置背景位于仓库根目录的 `assets/world/` |
| `runtime/js/` | 浏览器驱动、动作执行、渲染和画面检查 |
| `scripts/` | 启动和平台辅助脚本 |
| `~/.unlimited-studio/generation/` | 本机任务、素材和成片，可由 UNLIMITED_STUDIO_HOME 指定数据根目录 |

源码仓库另含 `tests/` 下的 Python 和 JavaScript 测试。测试与打包步骤见仓库的 `docs/validation.md`。发布前请检查模型、素材和第三方软件的许可。不要分享 `.env`、运行目录、个人素材或模型缓存。项目许可见 [LICENSE](LICENSE)。
