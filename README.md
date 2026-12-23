# Unlimited Studio

用同一个角色拍第二部片时，可以从上一部留下的表演开始。Unlimited Studio 把角色、表演和剪辑工程分别保存。角色保留画稿与绑定，表演记录它在场景里怎样走、停、看和伸手。剪辑工程可以引用同一段表演，再调整节奏、机位和台词。

[观看《山口来信》示例成片](examples/last-light.mp4)

示例有两个镜头。信使穿过山口，切到旅人停步招手。打开工程，把第一镜的速度改为 1.5 倍，生成预览并收藏为「赶路」。新建一部片子，在信使的角色卡里选「赶路」，就能带走这段表演。原来的表演和已经导出的影片各自保留。

## 打开工作台

推荐使用 Python 3.12、Node.js 24、Chrome 或 Chromium、FFmpeg（含 ffprobe）和 [Unlimited Motion](https://github.com/unlimited-design/unlimited-motion) 接口 v1。缺少系统 librsvg 时使用随依赖安装的 resvg-py。

**源码包用户**解压后保留两个并排的目录，进入 `unlimited-studio`，直接执行下方的安装和启动步骤。

**从 Git 安装**时，以下命令默认检出[联调记录](docs/validation.md)中的配套 Motion 提交。可通过 `MOTION_REF` 指定其他完整提交 SHA。已有两个本地仓库时，直接进入 Studio 目录执行最后一条检查命令。

```sh
(
  set -e
  MOTION_REF="${MOTION_REF:-8d02d03e47dfa968a2d71568820a5eec7b540140}"
  git clone https://github.com/unlimited-design/unlimited-motion.git unlimited-motion-core
  git -C unlimited-motion-core checkout --detach "$MOTION_REF"
  test "$(git -C unlimited-motion-core rev-parse HEAD)" = "$MOTION_REF"
  git clone https://github.com/unlimited-design/unlimited-studio.git
)
cd unlimited-studio
python3.12 scripts/package_studio.py --check
```

**安装和启动**（首次安装后，macOS 也可双击 `Open Studio.command`）

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
./scripts/studio --open
```

默认打开[新建生成](http://127.0.0.1:7816/)。点击顶部的[剪辑台](http://127.0.0.1:7816/editor)进入时间线。已在其他目录安装 Motion 时，用 `UNLIMITED_MOTION_ROOT` 指向它。工程、角色原稿、绑定和历次导出默认存放在 `~/.unlimited-studio/`，可用 `UNLIMITED_STUDIO_HOME` 指定工作目录。

常规生成可在「编导模型」中选择 DeepSeek Flash（官方 API）或 GPT-6.3 Astra（OpenRouter）。在 Studio 根目录 `.env` 填写对应的 `DEEPSEEK_API_KEY` 或 `OPENROUTER_API_KEY` 后重启。详见[模型与授权](docs/models.md#常规生成的组合与授权)。

[SVG 动效](http://127.0.0.1:7816/create?mode=svg) 默认使用基础预设。自定义动作可选择本地 Qwen3-VL、OpenRouter GPT 或 DeepSeek 官方 API，再选择「原版 Agent Skill」。三种模型按同一份规范编写 `take.json`，Motion 在本机绑定、预览和导出。分层全身人物支持发梢随动，背景可选内置场景、柔光棚拍、深色、山景或透明 WebM。脚本校验失败时，原模型最多自动返修一次。参见[授权与修改流程](STUDIO.md#原版-agent-skill)。

## 从生成到工程

需要 **Motion 接口 v1**。先检查目标引擎包含 `motion/interface.json`，在配套版本发布前请选择已迁移的本地副本。默认依次查找同级的 `unlimited-motion-core`、`unlimited-motion`。设置 `UNLIMITED_MOTION_ROOT` 时仅使用该路径。原有工程继续使用同一 SQLite 数据库、角色库和导出记录。

1. 在 [新建生成](http://127.0.0.1:7816/create) 选择常规生成、SVG 动效或图片创意动画。用 Motion 的 `assets/cast/compass.svg` 体验物品的「基础模式 → 小跳后落地」，无需 API 密钥。
2. 在任务卡或 [作品库](http://127.0.0.1:7816/library) 点「＋ 添加到剪辑台」，选择目标工程后点击片名。也可在剪辑台点击「＋ 添加成片」。
3. Agent Skill 成片复制已校验的画稿、骨骼和动作，可调幅度、锁机位、收藏表演。其他成片复制为独立视频片段，支持调速、字幕、配音和排序。删除生成视频不会破坏已导入的镜头。
4. 选择导出画幅。默认 16:9，还可选 9:16、3:4、1:1。合片时等比缩放并补边。

[使用说明](STUDIO.md) · [模型、自动骨骼和发送范围](docs/models.md) · [验证与打包](docs/validation.md) · [第三方组件](THIRD_PARTY_NOTICES.md)

## 从角色到成片

1. **选角色或导入原画。** 工作台自带三组角色与表演。导入 SVG 会调用 Motion 建立初始绑定。PNG、JPEG 由 Motion 在支持的 Metal 或 BF16 CUDA 环境中调用百度 Unlimited-SVG，首次使用可能需要下载权重。
2. **编排镜头。** 从表演库添加镜头，调整顺序、速度、动作幅度和摄像机。生成预览会按修改后的动作数据重新渲染。满意后可以把它命名收藏，在其他项目里复用。
3. **加台词并导出。** 每镜可以写一句字幕、选择配音。导出生成 1280 × 720、24 fps 的 H.264 MP4，内含 AAC 音轨和可选软字幕。导出记录保留每版影片和镜头参数清单。字幕轨可在播放器里切换。

## 可选配音

常规生成默认使用 Edge-TTS 晓伊，也可选 MiniMax。两者都需要联网，发送旁白前会逐项确认。Edge-TTS 无需配音密钥。

生成页和剪辑台共用 `MINIMAX_API_KEY` 与 `MINIMAX_REGION`。可在 Studio 根目录的 `.env` 中配置后重启。留空或 `cn` 使用中国区，国际站账户填 `intl`。剪辑台另用 `MINIMAX_VOICES_JSON` 配置音色，例如 `MINIMAX_VOICES_JSON='{"旁白":"your-voice-id"}'`。网页仅显示音色名称。选择配音并确认导出后，剪辑台才会把对应台词交给 MiniMax。若配音长于镜头，导出会指出镜号，可缩短台词或放慢镜头。

## 接入自动化

`GET /api/library` 读取角色、表演、工程与导出记录。脚本与编辑器共用同一组 JSON 命令：

```http
POST /api/command
Content-Type: application/json

{"op":"export","id":"last-light","revision":1}
```

从工程读取当前 revision 再提交。返回的 task 可在 `GET /api/task/<task>` 查询，完成后从 `/media/<result.id>/film.mp4` 获取影片。项目参数和镜头清单位于同目录的 `project.json`。有台词时还可以取 `captions.srt`。

Unlimited Studio 负责保存素材、编排和交付。Unlimited Motion 负责把角色画稿、骨骼绑定和动作曲线渲染成可剪辑的镜头。当前每镜引用一位角色的一段表演，镜头之间以硬切拼接。


生成队列和成片列表分别由 `GET /api/jobs` 和 `GET /api/runs` 提供。使用最新工程版本向 `/api/command` 发送 `{"op":"add-generated","id":"last-light","revision":1,"run":"<成片 id>"}`，随后查询工程任务。导入检查已完成的成片和版本指纹，拒绝过期工程。生成媒体使用 `/generated/`，工程媒体仍使用 `/media/`。
