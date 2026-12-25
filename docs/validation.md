# 两仓验证

## 配套提交和 CI

本版默认配套 [Motion `d60e4badc811d2ba934d3bf801ed613923789438`](https://github.com/unlimited-design/unlimited-motion/commit/d60e4badc811d2ba934d3bf801ed613923789438)。工作流和 README 的安装命令都固定到该提交。

1. 从 Motion 的接口 v1 提交运行引擎测试。在该仓库用 `git rev-parse HEAD` 取得完整提交 SHA。确认提交已能从组织的 Motion 仓库检出。
2. CI 优先使用手动运行时的 `motion_ref`，其次使用 GitHub Actions 变量 `MOTION_REF`。两者都未指定时，使用工作流中固定的提交。分支名或缩写会在拉取引擎前被拒绝。
3. 在 Actions 的 **Studio and Motion integration** 成功运行记录中查看任务摘要，核对 Studio 与 Motion 的两个 SHA。在发布说明中列出这两个提交号，方便用户复现联调环境。若 Motion 经 squash 合并后 SHA 变化，请同步更新工作流、安装命令和这里的配套提交，检查是否设置了覆盖变量并重跑。

本地只需指定 `UNLIMITED_MOTION_ROOT` 或使用并排目录。源码检出后可先在 Studio 根目录执行 `python3.12 scripts/package_studio.py --check`。这一步用标准库检查接口、命令和两仓打包清单，无法验证尚未发布的远端提交。通过后再安装依赖。双仓源码包已包含配套引擎，解压后按 [README](../README.md#打开工作台) 安装。

## 隔离测试

先按 Motion 的 `docs/engine.md` 验证 Skill、CLI、扩展引擎和 JS。Studio 需使用同一份接口 v1 引擎。以下命令在 Studio 根目录运行。

```sh
export UNLIMITED_MOTION_ROOT="$(cd ../unlimited-motion-core && pwd)"
export UNLIMITED_STUDIO_HOME="$(mktemp -d)"
export STUDIO_TEST_OUTPUT="$UNLIMITED_STUDIO_HOME/verification"
```

`test_studio.py` 检查历史导出只读访问、媒体范围请求和目录边界。`test_integration.py` 在随机端口验证三个导航入口、旧书签跳转、基础预设、Agent 预览与确认、下载和删除撤销。Agent 的外部模型使用固定回包。设置 `STUDIO_TEST_OUTPUT` 可额外保存测试片，请指定空目录。

`tests/test_shot_revision.py` 使用合成语音、真实 Motion、浏览器和编码器检查改词后口型、后续镜头时间、未改镜头的原声、连续修改和字幕画面。源码包浏览器测试还检查取消配音授权、仅改字幕生成新版本和移动端排版。

## 工作台验证

在项目根目录激活虚拟环境，准备 Node.js、Chrome 或 Chromium、FFmpeg 和 FFprobe。页面、队列和渲染检查使用本地浏览器。模型测试使用模拟回包。

```sh
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q -ra tests test_studio.py test_integration.py
node --test tests/js/*.test.mjs
node scripts/check_studio_queue.mjs
```

`./scripts/studio` 与 `python studio.py` 都启动同一个工作台。启动后在另一终端运行 `node scripts/check_local_studio.mjs`，检查桌面和移动端导航及生成模式切换。服务使用自定义端口时，可传入地址，例如 `node scripts/check_local_studio.mjs http://127.0.0.1:8766`。

## 常规生成、图片创意动画与授权

```sh
python -m pytest -q tests/test_cloud_config.py tests/test_deepseek.py tests/test_generation_options.py tests/test_local_studio.py tests/test_creative.py tests/test_paper_portrait.py
node scripts/check_cloud_config.mjs http://127.0.0.1:7816
```

DeepSeek 测试使用模拟回包，检查官方地址与密钥隔离、缩略图、流式回执、L3 审片、失败与续跑、双模型并发和镜头数冲突。常规生成测试覆盖 8 种带图策略与 2 种配音的 16 种组合，检查默认 Edge-TTS 晓伊、MiniMax 可选以及旧配音任务重新授权。模拟云端分镜和编码器检查原图运镜、语音分派、时间轴、模型失败和续跑授权。旧版本地任务不可自动改用云端。原图运镜和自动步态可通过 `local-plan.json` 检查云端分镜回执，实际成片信息见 `evidence.json`。

浏览器脚本使用本机工作台，检查常规生成、创意动画、Q 版人像、配音、SVG 和自动骨骼的配置提示。脚本拦截正式提交，仅发送不含图片的预检请求。在没有 `.env` 且未设置 API 密钥的独立源码包上，可以追加 `--empty` 断言未配置状态。切换到全本地 SVG 时不应显示云端配置提示，切换到云端步骤时只列所需的缺失项。测试值可用于验证授权流程，账号权限和成片质量需另行实测。

### 常规生成的讲解员

在 Studio 运行 `python -m pytest -q tests/test_presenter.py`、`node --test tests/js/presenter.test.mjs`。在配套 Motion 运行 `python -m pytest -q tests/test_portrait_speech.py`。渲染测试使用合成音频、Chromium 和 FFmpeg 核对脸部变化、字幕与图解区域。两仓分别检查长片的 24、30 fps 驱动、错位时间戳、存档复用、断点授权与精修时的音频校验。

手工验收时，选「常规生成 → Q 版讲解员」，上传有权使用的照片，核对识图授权，再确认预览。用四个分镜生成超过 12 秒的讲解，逐镜检查停顿闭口、连续表情、图解和字幕遮挡。保存造型，移除照片后复用，确认编导与配音授权不含原图。从作品库选择一镜修改台词，回看新旧两版。再仅修改字幕，确认没有发起配音请求。

### Q 版人像配音

运行 `python -m pytest -q tests/test_paper_portrait.py` 和 `node --test tests/js/paper_portrait.test.mjs`。用合成语音数据或模拟回包检查独立授权、重复提交、超时长报错、带声和无声视频的轨道。SVG 测试检查画稿保持不变、嘴唇填充与舌头裁剪共享轮廓、停顿闭口及下巴和眉毛的联动。

在带有识图配置的本机测试工作台运行 `check_cloud_config.mjs` 时，浏览器可模拟人像确认与成片提交，真实请求仅限预检。实片验证时，选用含明显停顿的短句，检查开场、起音、停顿、点头和尾音。核对 `evidence.json` 中的 `render.speech` 与最终 MP4 的实际音轨，检查闭口时有无残留嘴形、转头时五官有无漂移。音量与开合的相关性只能说明节奏，具体发音及自然度仍需原速审片。

## 模块与运行路径

| 路径 | 检查重点 |
| --- | --- |
| `studio_app/web.py` 和 `studio_app/static/` | 新建生成、队列、成片、单镜精修、自动绑定 |
| `studio_app/pipeline.py` 和 `runtime/js/` | 分镜、语音、角色、动作、渲染和质检 |
| `studio_app/svg_task.py` 和 `motion/svg_drivers.py` | SVG 导入、物品分层、图层与骨骼驱动、双路对比 |
| `studio_app/creative.py` 和 `runtime/js/creative.mjs` | 图片创意动画、离线浏览器执行、Python 动作求解 |
| `studio_app/rig_service.py` | 默认本机推理、隔离进程和单次授权的 API 识别 |

本机识别需按[模型说明](models.md)安装权重。可在自动骨骼页上传一张有权使用的完整站姿图，选择本机识别，核对关键点、支撑脚和预览视频。工作台使用 `~/.unlimited-studio/generation/` 的任务路径。提交在线任务前核对模型配置、素材授权与费用。

## 工作台源码包

双仓源码包包含 Unlimited Studio 和配套的 Unlimited Motion。发布前请核对两个项目的 `LICENSE` 和 `THIRD_PARTY_NOTICES.md`，确认归档中没有 `.env`、密钥、用户素材、任务记录、模型权重或本机缓存。

```sh
mkdir -p dist
python scripts/package_studio.py dist/studio.tar.gz
mkdir dist/check
tar -xzf dist/studio.tar.gz -C dist/check
(
  unset UNLIMITED_MOTION_ROOT
  app="$PWD/dist/check/unlimited-studio"
  python3.12 -m venv "$app/.venv"
  export PATH="$app/.venv/bin:$PATH"
  python -m pip install -r "$app/requirements.txt"
  python -m pip check
  node scripts/check_package.mjs dist/check
)
```

打包脚本按 `scripts/sources.json` 收集运行所需的源码、示例素材、`.env.example`、文档和许可文件，并拒绝覆盖已有归档。新增或移除运行文件时，请同步更新清单。测试、CI 和打包脚本保留在开发仓库中。

## 视觉验收

改动角色动作、画稿、镜头或成片渲染后，重新导出受影响片段，交给独立审片人检查匿名样片。记录文件路径或 SHA-256、帧率、覆盖范围、时间码和结论。步态覆盖完整周期、收步和转身，手势覆盖准备、击点、停留和收回。只看帧序列时，原速自然度与音画同步保留为未判定。

## SVG 动效组合验证

启动工作台后，在项目根目录运行以下检查。浏览器脚本仅调用本机预检，覆盖基础模式 3 种、Agent Skill 三种模型与三种转换的组合 9 种、Qwen3-VL 与 GPT 的识别和驱动组合 54 种，共 66 种。另对 3 种 Skill 编排模型分别验证 5 种背景和切回基础模式，合计 81 次预检。不会提交生成任务。

```sh
python -m pytest -q tests/test_svg_basic.py tests/test_svg_local.py tests/test_svg_task.py tests/test_rig_preflight.py tests/test_agent_skill.py
node scripts/check_svg_choices.mjs http://127.0.0.1:7816
```

基础模式可先用透明背景单主体 SVG 在无密钥、无权重的环境下验证。再用正面动物照片，选择「基础模式」、动物、本地 MLX Q8、自动去背景、「小跳后落地」、9:16、5 秒、柔光棚拍和自然拟音，关闭插画预处理。检查 `binding.json`、`rig.json`、`take.json`、`route.json` 和 `evidence.json`。确认 `route.solver` 为 `classic`，`cloud_services` 为空，全片 150 帧。检查蓄力、离地、收爪、触地和回稳，不应有整幅图同步压扁、接缝断裂或明显脚滑。原速自然度和音画同步需连续播放确认。

本地 AI 复现时，选用一张自行准备的正面动物照片，关闭插画预处理，开启去背景，选择 MLX Q8、本地 Qwen3-VL 图层识别和编排、原生 SVG 图层动效、好奇歪头、竖版 9:16、5 秒、自然拟音和柔光棚拍。检查任务目录的 `vector.json`、`recognition.json`、`route.json`、`motion.json` 与 `evidence.json`。首次转换检查实际 Metal 设备和时间，复用矢量结果时关注 `cache_hit`。逐帧检查头部与耳朵、眼睛和胡须随动，颈部接缝、前爪稳定及收回。云端效果、原速观感和音画同步需要分开验收。

### Agent Skill 验证

`tests/test_agent_skill.py` 固定编排回包，实际执行 `scripts/motion make`、`check` 和 `finish`。覆盖改稿、拒绝旧版本、指纹变更、服务授权和直接出片。三种模型的接口测试使用模拟回包，分别检查请求内容、密钥隔离、模型回执、禁止回退和返修权限。真实本地推理需要预先安装 Qwen3-VL，云端联调需要单独配置所选模型的密钥。

`tests/test_agent_skill.py` 还覆盖未知关节、时长不符、无效 JSON、返修次数上限、诊断文件隔离和模型回执错误。`test_integration.py` 以 libvpx 解码验证 WebM 同时含有透明与不透明像素，并核对作品库下载的 WebM 与原文件一致。分层全身人物的离线测试在 Motion 的 `tests/test_portrait_motion.py` 中。实际审片应另查起跳、最高点、落地及停稳全程，不能只看构图抽帧。

离线验证可以直接用 Motion 仓库的 `assets/cast/compass.svg`，无需照片和转图模型。

1. 在「SVG 动效」中选择「本地 AI · Qwen3-VL」「器物」「原版 Agent Skill」，设为 16:9、3 秒、静音，保留动作检查。
2. 输入「金色罗盘保持正立，缓慢向上悬浮，再回落到原位，最后停稳。镜头固定。」提交。下载第一版 `take.json`，检查 `score` 中的抬升高度 `lift` 是否先升后降，机位是否稳定。
3. 填写「将最高点的抬升高度改成 120，保持镜头静止、时长和背景不变，最后回到原地停稳。」重新检查。对比两版脚本及动作检查片，确认修改体现在关键帧里。若原高度已是 120，请另选目标值。
4. 确认第二版出片。检查 `evidence.json` 中 `agent.actual_model` 为本地模型，`cloud_services` 为空，输出为 72 帧。该操作只验证这次编排和返修，其他素材仍需单独审片。

真实联调时使用单主体 SVG。选择本地 Qwen3-VL 时不应出现云端授权。选择 GPT 或 DeepSeek 时，确认授权的文字范围及服务名称。检查队列进入待确认状态。导出一份调过关节的骨架并重新上传。确认旧版可回看，新版的 `state.json` 中 `reviewed_inputs` 与出片后的 `film_inputs` 一致。用分层半身像测试「轻快起跳，头发随动」时，逐帧检查发梢相对头部的滞后、下颌宽度、领口接缝及底部裁切。先确认测试素材可用于该服务，私人参考图和运行证据不要纳入仓库。
