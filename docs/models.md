# 模型与本地推理

## SVG 基础模式

基础模式直接使用 [Unlimited Motion 的轮廓绑定](https://github.com/unlimited-design/unlimited-motion/blob/1928efdd677dadae49d974e957496e3112d3220d/unlimited_motion/autobind.py) 和 [骨骼求解](https://github.com/unlimited-design/unlimited-motion/blob/1928efdd677dadae49d974e957496e3112d3220d/unlimited_motion/rig.py)。工作台通过 `motion/classic.py` 与 CLI 共用 `unlimited_motion/autobind.py` 和 `unlimited_motion/rig.py`。工作台用内置动作轨道生成 `take.json`，由 Score 采样和 Stage 渲染。单主体 SVG 可直接使用，轮廓法无需 DWPose、Qwen、GPT 或转换权重。上传 PNG/JPG 时独立选择转 SVG 服务。本地转换需安装 MLX Q8。

| 主体 | 支持的动作和参数 |
| --- | --- |
| 动物 `animal` | 小跳后落地 `hop`、好奇歪头 `tilt`、轻轻点头 `nod` |
| 人物 `human` | 小跳后落地 `hop`、好奇歪头 `tilt`、挥手问好 `wave` |
| 器物 `object` | 小跳后落地 `hop`、轻轻摇摆 `sway`、悬浮后停稳 `float` |

建议使用主体完整、背景透明、肢体分明的画稿。带 `data-bone` 的分层素材要与对应骨架匹配。轮廓法只估算关节位置，遮挡或坐姿可能影响发力感。正面动物跳跃在检测到成对前爪时使用连续网格，直接由 SVG 生成表面。要按描述编排或分开驱动多个主体，请改选本地或云端 AI。

向 `POST /api/svg-motion/preflight` 发送以下参数即可试用预检。正式提交到 `POST /api/svg-motion` 时补充 `image_b64`。基础模式的动作由 `preset` 指定，可以省略 `topic`。如填写，须与预设中文名一致。

```json
{"image_name":"animal.svg","kind":"animal","planner":"basic","preset":"hop","recognizer":"structure","driver":"rig","duration":5,"aspect":"9:16","audio":"foley","background":"studio","cloud_consent":false,"approved_services":[]}
```

## SVG 本地模型

准备可执行的 `llama-server` 和 Studio 启动说明中列出的媒体依赖。在虚拟环境中执行 `python -m studio_app.local_model`，下载 [Qwen3-VL-4B-Instruct GGUF](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF) 的 Q4_K_M 权重与 F16 视觉投影文件。命令会校验 SHA-256，重复执行会检查已有文件。已有权重也可以放在下表指定的目录，需与 `studio_app/local_model.py` 锁定的文件名和摘要一致。权重和成片均不进入源码包。

| 可选配置 | 默认值 | 用途 |
| --- | --- | --- |
| `QWEN_VL_DIR` | `.models/qwen3-vl-4b` | 权重与投影文件所在目录，支持绝对路径或相对项目根目录 |

Qwen3-VL 仅用于 SVG 动效的本地图层识别与动效编排。模型通过独立回环端口、临时鉴权和离线模式运行，每次推理完成或失败即关闭。

## 常规生成的组合与授权

常规生成的 `provider` 可选 `openrouter`（默认，GPT-6.3 Astra）或 `deepseek`（直连 [DeepSeek 官方 API](https://api-docs.deepseek.com/zh-cn/)，模型 ID 为 `deepseek-flash`）。所选编导负责分镜、识图、镜头代码和自动返修。打开 L3 时，DeepSeek 编导直接调用官方视觉接口，GPT 编导通过 OpenRouter 调用 DeepSeek 审片。单镜画面精修仍需另行授权 OpenRouter。

DeepSeek 与 GPT 的授权分开。使用 DeepSeek、原图运镜和 Edge-TTS只需 `DEEPSEEK_API_KEY`。Seedream 插画另需 OpenRouter 密钥，千帆转 SVG 另需千帆密钥。带图流程可选「保留原图」并使用 4 个分镜来依次展示照片、细节、像素和清晰度对比。

常规生成的 `tts` 默认为 `edge`（晓伊，`zh-CN-XiaoyiNeural`），也可以选 `minimax`。带图策略与配音相互独立。模型或配音失败会报错，不会替换为其他服务。Edge-TTS 走 Microsoft 在线服务，无需密钥。两种在线配音都只接收旁白和语音参数。两者都需要单次授权，`approved_services` 必须包含对应的 `edge` 或 `minimax`。

| 带图策略 | 执行与数据范围 |
| --- | --- |
| `original` | 原图在本机运镜，保留全图和细节。编导使用最长边 896 像素的缩略图，需单独授权所选编导看图。眼部特写要求能定位双眼和高光。 |
| `auto` | 根据内容选择识图、分层或绑定，插画风格请求可能调用 Seedream。 |
| `auto_stride` | 本机识别站姿人物或四足动物、生成步态。需安装相应的姿态权重。所选编导另需看图授权。绑定失败会停止。 |
| `diagram` | 本机测量平面色块。所选编导接收布局摘要。 |
| `cutout` | 本机去背，提取透明主体。所选编导接收主体特征与色板。 |
| `illustrate` | 编导拟定提示词，OpenRouter 接收提示词和参考图，生成 Seedream 插画，再在本机去背。 |
| `illustrate_svg` | 增加千帆授权，把去背后的插画转为 SVG。 |
| `stylized_rig` | 多关节矢量角色。所选编导根据主体特征生成角色和动作代码。 |

不带图时选择 `auto` 或 `original`。带图时的原图运镜、自动步态采用云端结构化分镜和本机合成，支持 1 到 6 镜、12 到 30 fps，支持单镜修改配音和字幕，不提供画面代码精修。云端代码流程可选择 L3 审片，另需确认发送符合条件的渲染抽帧。其他入口的服务选择保持不变。

### 工作台接口

1. 发送 `POST /api/generate/preflight`，提供 `topic`、`provider`、`image_mode`、`tts`、`has_image` 和 `l3_audit`。此步无需发送图片。返回 `services` 和 `errors`。预检检查本地工具与所需环境变量的存在和格式，不会联网试用密钥。账号权限、配额和密钥有效性以服务实际回包为准。
2. 有错误时先按提示修复。有云端服务时，逐项展示名称和数据范围，取得当次授权后再提交。`POST /api/generate` 使用相同参数，带图时附加 `image_name` 和 `image_b64`。仅在完成授权后设置 `cloud_consent=true` 并将获准的服务 ID 放入 `approved_services`。后端按实际图片和选择重新检查，缺项会在创建任务前停止。
3. 续跑时用 `{"resume_id":"任务编号"}` 预检，重新取得本次许可，再向 `POST /api/jobs/resume` 发送 `id` 和授权字段。服务端沿用原任务的模型、策略、配音和帧率。旧版云端任务记录为 `tts=system` 时，预检列出 Edge-TTS，只有本次授权通过才会改用它，取消授权不修改记录。新任务不再接受 `system`。旧版本地编导任务可查看已有成片，不能续跑或改用云端继续原任务。如需重新生成，请选择当前支持的模型新建任务。
4. 作品库从 `GET /api/runs` 读取分镜、`edit_modes` 及可选音色 `voices`。向 `POST /api/generate/preflight` 提交 `edit=true`、`edit_kind`、`run_dir`、`shot_id` 及下表字段。通过预检后，将相同请求和本次授权提交至 `POST /api/edit`。使用返回的任务编号查询 `GET /api/jobs?ids=<任务编号>`。

| edit_kind | 参数 | 发送范围 |
| --- | --- | --- |
| `caption` | `text`，允许清空 | 本机替换字幕，不请求配音或模型 |
| `speech` | `text`、`tts`、`voice` | 仅向所选语音服务发送本镜台词及语音参数 |
| `visual`（默认） | `note` | OpenRouter 接收原有分镜、镜头代码和修改意见。单独开启 L3 时还需审片授权 |

新版本写入独立任务目录。修改配音会根据新语音重算本镜时长、词时间、字幕和后续镜头的起点。仅改字幕时按文字长度在原有语音区间内分配显示时间。每次输出重新渲染和编码整片。

任务位于 `~/.unlimited-studio/generation/studio_jobs/<任务编号>/`。结构化路径的 `local-plan.json` 记录分镜、素材和推理回执，续跑可复用相同请求的分镜。`timeline.json` 记录时间，`evidence.json` 记录模型、实际配音和成片摘要。请勿公开任务目录。

## 图片创意动画

「剪纸动画」默认选中「Q 版人像 · 先预览」。上传单人正面照后，先预览并确认头像，再选择场景和动作。其他题材可切换到「通用剪纸」，直接填写创意描述。

普通创意动画和 Q 版人像预览都只使用 OpenRouter 的 GPT-6.3 Astra。表单先向 `POST /api/creative/preflight` 发送 `{"provider":"OpenRouter"}`，预览人像时另带 `"portrait":true`。预检无需图片、创意描述或密钥。服务返回 `services` 和 `errors`，缺少配置时页面阻止上传。

确认后才向 `POST /api/creative` 或 `POST /api/paper-portrait/start` 发送图片，使用 `provider="OpenRouter"` 和 `cloud_consent=true`。服务端再次校验模型、授权和密钥，失败时不会创建任务或启动人像预览。已确认的人像可在本机合成剪纸动画，无需再次识图。

### 常规生成的 Q 版讲解员

策略 `q_presenter` 需要支持 `portrait_timeline_drive` 的配套 Motion。用「常规生成」选择此策略，上传单人正面照，单独授权 OpenRouter 识图。已有图片时点「授权绘制 Q 版讲解员」。造型由本机 SVG 图元绘制。每次重绘重新申请识图授权。确认前可修改造型要求。预览令牌一小时后过期。主动保存的角色只把造型参数和画稿校验值存入当前浏览器，复用时重新预览和确认，无需再次识图。清除原图草稿和移除角色存档是两个独立操作。

编导和配音在提交视频时另行确认。默认编导使用 OpenRouter，另可选 DeepSeek。Edge-TTS 晓伊只发送旁白和语音参数，MiniMax 需另配密钥。原图和角色造型不随编导、配音或精修请求上传。可选视觉审片检查独立图解。已确认的角色参数保存在本机任务目录，用于续跑和精修。

默认全程出镜，可选首尾或仅首镜。人物、图解和字幕独立合成。配音决定时长，支持 24、30 fps 等工作台帧率。Motion 使用词时间戳、音量和频谱估计嘴唇开合与圆唇程度，停顿时闭嘴。该方法不识别具体音素。关闭自然表情仍能保留口型同步。

续跑需要重新确认服务，检查音频、旁白、时间戳及角色校验值。在作品库中改台词会保留已确认角色，更新声音、字幕和口型。精修画面则沿用原旁白。

### Q 版人像配音

确认画稿后，填写「角色台词」，选择 Edge-TTS 晓伊或 MiniMax 甜美女声。台词留空时仍生成无声短片，不调用语音服务。三个场景和三个动作都支持配音。画面为 12 秒、1280 × 720、30 fps，开场预留 2 秒给纸门展开。建议 30 字以内，最多 60 字。合成后若超出时长，会提示缩短台词，保留已确认的画稿供重试。

1. 向 `POST /api/paper-portrait/preflight` 发送 `{"tts":"edge"}` 或 `{"tts":"minimax"}`。检查配套 Motion 是否提供 `portrait_speech_drive`，以及所需服务配置。授权识图与授权配音相互独立。
2. 向 `POST /api/paper-portrait/film` 提交 `token`、`sha`、`scene`、`motion` 和 `share=true`。有声版还需要 `dialogue`、`tts`、`cloud_consent=true` 和只包含所选配音服务的 `approved_services` 数组。无声版可以省略这些附加字段。更换台词或音色可复用同一份有效画稿。
3. 在线配音只接收台词及语音参数。Motion 在本机根据词时间戳和音频特征计算逐帧口型，Studio 改变原有 SVG 轮廓，合成 AAC 音轨。原图和台词文本不进入任务记录或成片报告。作品库中的视频包含可听见的台词，分享前请检查内容。

## 云端服务与骨骼识别

如根目录没有 `.env`，复制 `.env.example` 为 `.env`。按页面提示填写缺少的项目，每行一项，然后重启工作台并刷新页面。已设置的进程环境变量优先。不要把密钥放进工作台表单、命令行参数、样例或任务描述中。

| 功能 | 变量 | 说明 |
| --- | --- | --- |
| 常规生成与 SVG 原版 Skill · DeepSeek 官方 | `DEEPSEEK_API_KEY` | `https://api.deepseek.com/chat/completions`，使用 `deepseek-flash`，不会切换到 OpenRouter |
| OpenRouter 编导、识图和生图 | `OPENROUTER_API_KEY` | 文本编排使用 `openai/gpt-6.3-astra`，指定的视觉审查使用 `deepseek/deepseek-v4.1-flash`，Seedream 图片使用 `bytedance-seed/seedream-4.5` |
| API 自动绑定 | `OPENAI_API_KEY` 或 `OPENROUTER_API_KEY` | 前者请求 `gpt-5-mini-2025-08-07`，后者请求 `openai/gpt-5-mini`，实际模型以服务回执校验 |
| 云端转 SVG | `QIANFAN_API_KEY` | 千帆 unlimited-svg |
| 语音 | `MINIMAX_API_KEY`、`MINIMAX_REGION` | 生成和重配音共用地区。留空或 `cn` 使用 `api.minimax.cn`，`intl` 使用 `api.minimax.io`。其他值阻止 MiniMax 请求。Edge TTS 也需要网络 |

密钥存在只代表配置已读取。模型访问权限、响应格式和费用由服务商决定。未授权公开的图片只在本地处理。如需使用云端识图或抽帧审查，须事先确认授权和图片的公开范围。

## 自动绑定

打开 Unlimited Studio 的 `/rig` 页面，默认走本机推理。将合法取得的权重放到 `~/.cache/rtmlib/hub/checkpoints/`。

| 任务 | 文件 |
| --- | --- |
| 检测 | `yolox_m.onnx` |
| 人体关键点 | `rtmw-dw-x-l_simcc-cocktail14_270e-256x192_20231122.onnx` |
| 四足关键点 | `vitpose-b-apt36k.onnx` |

独立 Linux 运行环境可以在启动进程前导出 `MOTION_RIG_RUNTIME`，在其 `runtime/` 放置兼容的运行库，在 `weights/` 放置模型。参考 Motion 的 `requirements-rig-linux.lock` 的平台限制。

选择 API 后需要再次勾选本次图片授权。后端先规范化图像，再请求 17 个关节、置信度与主体框。回执不符、未授权或未配置时会报错。接触或画稿检查未通过时保留骨架与警告，不生成误导性的预览。API 姿态识别只适用于自动绑定入口。其他抠图、分层和本机姿态处理走各自的本地实现。

## SVG 与图片处理

### 安装和运行

在 Apple Silicon 上使用 Python 3.12 和 Metal。首次安装需要网络，模型放在被忽略的 `.models/` 下，打包时排除。工作台生成不会自动下载这两个模型。

```sh
source .venv/bin/activate
brew install llama.cpp
python -m studio_app.local_model
(cd "${UNLIMITED_MOTION_ROOT:-../unlimited-motion-core}" && python -m motion.metal)
./scripts/studio
```

[Unlimited-SVG MLX Q8](https://huggingface.co/anionex/Unlimited-SVG-MLX-Q8) 使用百度 Unlimited-SVG 的 8 位权重。安装器按固定版本下载七个分片、配置、分词器及模型许可，使用 `runtime/metal/q8.sha256` 校验。`UNLIMITED_SVG_Q8_DIR` 未配置时指向 Motion 仓库的 `.models/unlimited-svg-q8`，目录内含 `venv/`、`weights/`、`ready.json` 和矢量缓存 `traces/`。安装中断后重复执行安装命令可继续下载。缓存包含上传图片生成的 SVG，需要清除本地素材时也请清理对应缓存。

### 各环节的数据范围

| 环节 | 本机路径 | 可选在线路径 |
| --- | --- | --- |
| 插画预处理 | 关闭，使用原图 | Seedream 接收原图与插画指令 |
| SVG 转换 | MLX Q8 或直接导入已有 SVG | 千帆或 GPT-6.3 接收处理后的图片或物品分块 |
| 图层识别 | Qwen3-VL 读取矢量预览，或直接读取已有分组 ID | GPT-6.3 接收 SVG 预览、图层摘要与动作描述 |
| 原版 Agent Skill | Qwen3-VL 按 Skill 规范编写动作脚本 | OpenRouter GPT 或 DeepSeek 官方 API 接收文字参数 |
| 其他动效编排 | 基础模式读取本地预设，或由 Qwen3-VL 根据识别结果和可用图层或骨骼输出关键帧 | GPT-6.3 接收文字指令、识别结果和结构摘要 |
| 驱动、声音和导出 | 原生图层、骨骼或双路对比。本机拟音、配乐或静音。MP4 或透明 WebM | 无 |

选择已有 SVG 会跳过插画和位图转换。多物品仅用 AI 图层动效。AI 编排的人物骨骼驱动需要完整正面姿态及本机 DWPose 权重。矢量模型对照片会产生插画化重绘，未必保留每一处花纹或提供完整分层。头部与身体共用轮廓时，可用识别结果驱动矢量控制点。复杂符号需先在绘图工具中展开为路径。

表单调用 `POST /api/svg-motion/preflight`，提交文件名、动作和选项，不含图片内容。接口返回 `services` 和 `errors`，只检查本机配置。`POST /api/svg-motion` 会重新校验。在线步骤需要 `cloud_consent=true` 和逐项匹配的 `approved_services`。仅本地时使用 `false` 和空数组。云端授权仅对本次任务有效。密钥在服务端读取，预检不验证账号额度。

API 参数 `engine` 可选 `mlx-q8`、`qianfan`、`gpt-6.3`。`recognizer` 可选 `local`、`structure`、`openrouter`。`planner` 可选 `basic`、`local`、`openrouter`、`agent`。选择 `basic` 时，识别固定为 `structure`，驱动固定为 `rig`，位图默认使用 `mlx-q8`。`driver` 的兼容值 `gpt` 表示原生图层驱动，实际编排模型由 `planner` 决定，另有 `rig` 和 `both`。界面默认基础模式。API 客户端应显式指定模型。省略 `planner` 时沿用旧版默认值（千帆、已有结构、OpenRouter 编排），未授权会停止。

透明通道和本地轮廓提取不需要 API 密钥。macOS 可通过 Swift 使用系统抠图。可选的 BiRefNet 需要另行安装 rembg 和相应权重。请勿将权重、缓存、个人素材或任务数据放进源码包。

## 原版 Agent Skill 与半身动效

`planner=agent` 用于单主体原版 Skill。必须另传 `provider` 选择模型。这样旧的图层和骨骼接口仍可使用 `planner=local` 或 `planner=openrouter`。三种模型读取同一份 Skill、格式说明和公开示例。服务端只接受动作数据，校验时长、画幅、关节和内置场景，不执行模型返回的命令。三个模型共用校验与返修流程。收到完整回包后遇到 JSON、时间、取景、关节或升降校验错误，使用同一模型自动返修一次。返修携带校验原因和失败脚本（最多 12000 个字符）。再次失败会在队列中显示具体错误。密钥、回执、响应截断或服务请求错误不触发脚本返修。模型不会自动切换，手动上传编辑稿也不会触发模型调用。

每个失败脚本保存到当前任务的 `diagnostics/vNNNN-请求标识-attemptN.json`，记录模型、回包摘要、错误和脚本文本。脚本可能包含用户描述，仅供本机排查，不通过素材下载接口提供，也不应随源码提交。成功版本的 `director.json` 中 `attempts` 记录编排次数，`corrections` 记录返修原因。

`background` 可选 `skill`（缺省，按模型选择的内置图层）、`studio`、`dark`、`mountain` 或 `transparent`。透明模式需要 `audio=none`，产物为 `film.webm`。队列的 `mp4_url` 字段兼容两种扩展名，校验摘要使用 `video_sha256`。

本地 Qwen 按 JSON Schema 生成脚本，只加载主权重，图层识别才需要视觉投影文件。三种模型生成的脚本都会检查时间轴。对「向上悬浮」「小跳」等明确的中文升降指令，如果 `lift` 全程不变，工作台会要求原模型补足升降变化。这项检查不覆盖所有措辞，也不拦截用户手动编辑的文件。需要停稳时，建议在修改意见中写明回落时间和最后的停留时长。

| `provider` | 运行条件 | 首次编排授权 | 文字返修授权 |
| --- | --- | --- | --- |
| `local` | 本机 llama.cpp 与 Qwen3-VL 4B 的 GGUF 权重 | 无 | 无 |
| `openrouter` | `OPENROUTER_API_KEY` | `agent-director-openrouter` | `agent-revise-openrouter` |
| `deepseek` | `DEEPSEEK_API_KEY` | `agent-director-deepseek` | `agent-revise-deepseek` |

导入 SVG 的本机预检示例

```json
{"image_name":"compass.svg","kind":"object","topic":"缓慢悬浮再落回原位","planner":"agent","provider":"local","recognizer":"structure","driver":"rig","background":"mountain","duration":3,"aspect":"16:9","audio":"none","auto":false}
```

1. 向 `POST /api/svg-motion/preflight` 发送选项。确认预检列出的服务后，向 `POST /api/svg-motion` 提交同一组参数、`image_b64`、`cloud_consent` 和 `approved_services`。云端编排只发送动作说明、时长、画幅、主体类型、关节名称等文字参数，不发送原图、SVG、骨骼坐标或预览。云端插画和转换单独授权。选择 `auto=true` 可直接出片。
2. 轮询 `/api/jobs`。状态为 `awaiting-review` 时查看 `/api/agent/{id}/{review_version}/action-check.mp4`。同路径可取 `staging-review.jpg`、`binding.html`、`binding-report.json`、`rig.json` 和 `take.json`。
3. 修改和确认均向 `POST /api/agent/{id}` 提交。上传 `rig` 或 `take` 文件内容时传入 `action=check` 和当前 `version`，仅调用本机 Motion。旧任务没有模型记录时仍能修改文件和确认出片。
4. 文字返修先提交 `{"action":"preflight","version":1}`。确认后用 `action=check`、同一版本号、`feedback` 和本次授权提交。云端模型还会收到当前 `take.json` 和修改意见。不能在返修时切换模型。每轮成功后写入新版本的 `director.json`，记录实际调用或本机文件修改。
5. 发送 `{"action":"approve","version":2}` 触发 `finish --approve`。实际版本号以队列为准。角色、骨架、脚本或场景指纹变化后需要重新预览。

分层半身像建议保留独立的脸、头发和衣服分组。原生图层驱动会查找嵌套分组，按画稿范围取景，保留 `director.json` 与约束后的 `motion.json`。起跳时检测蓄力、上升与复位，头发使用单独的滞后轨道。半身像只能表现头肩动作，无法验证脚部接触。需要完整跳跃时请提供全身画稿。


## 两仓路径与旧数据

Qwen 的默认缓存相对 Studio 根目录，MLX Q8 的默认缓存相对 Motion 根目录。若设置自定义位置，建议使用绝对路径，安装时向引擎进程导出同一个 `UNLIMITED_SVG_Q8_DIR`。工作台仅从 Studio 的 `.env` 和本机环境读取服务配置。不要把密钥写入源码。

旧工作台的 `runs/open_motion/` 不会自动迁入。需要旧成片时，请先停止服务，备份后将该目录的副本放入全新的 `$UNLIMITED_STUDIO_HOME/generation/`，保留其下的 `studio_jobs/` 和成片证据目录。切勿用副本覆盖已有工程。旧媒体 URL 在加载队列时转换。历史任务中包含的绝对路径和第三方配置可能失效，续跑前请重新核对。
