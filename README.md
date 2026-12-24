![Unlimited Studio · 从第一张分镜到最后一次剪辑。](docs/brand/cover.png)

**Unlimited Studio** 是一款运行在本机的动画工作台。你可以从一句话、一张图片或一份 SVG 开始，生成镜头、调整表演，再把镜头剪成带字幕和配音的短片。角色、表演和工程可以分别保存。

[**安装启动 →**](#打开工作台) · [本地示例](#先试一段本地动画) · [模型配置](#配置模型) · [手册](STUDIO.md)

[![剪辑台实景。左侧预览提灯信使越过山口，右侧调整镜头，下方是《山口来信》的两个镜头。](docs/brand/editor.png)](examples/last-light.mp4)

**山口来信** · [观看两镜成片](examples/last-light.mp4) / 信使穿过山口，旅人停步问好。

## 打开工作台

推荐 Python 3.12、Node.js 24、Chrome 或 Chromium、FFmpeg 和 FFprobe。工作台需要 [Unlimited Motion 接口 v1](https://github.com/unlimited-design/unlimited-motion/blob/main/docs/engine.md)。若系统没有 librsvg，工作台会使用依赖中的 resvg-py。

**已有双仓源码包**　解压后将 `unlimited-studio/` 和 `unlimited-motion/` 放在同一目录。进入 `unlimited-studio/`，跳到下方的「安装和启动」。

**从 Git 安装**　以下命令会克隆两个公开仓库，并将 Motion 固定在[通过联调的提交](docs/validation.md)。如果两个仓库已并排放置，在 Studio 根目录运行最后一条检查命令即可。

```sh
(
  set -e
  MOTION_REF="${MOTION_REF:-1780bc68d1751f59efc5d1d8b21ba94c50879f04}"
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

启动后打开 [新建生成](http://127.0.0.1:7816/create)。工作台优先查找同级的 `unlimited-motion-core`，其次查找 `unlimited-motion`。设置 `UNLIMITED_MOTION_ROOT` 时仅使用该目录。工程和导出记录默认保存在 `~/.unlimited-studio/`，可用 `UNLIMITED_STUDIO_HOME` 更改。

## 先试一段本地动画

1. **生成。** 打开 [SVG 动效](http://127.0.0.1:7816/create?mode=svg)，选取 Motion 仓库中的 [compass.svg](https://github.com/unlimited-design/unlimited-motion/blob/main/assets/cast/compass.svg)。主体选「物品」，用基础模式的「小跳后落地」预设。导入现成 SVG 无需模型密钥。
2. **剪辑。** 在任务卡或[作品库](http://127.0.0.1:7816/library)中选「＋ 添加到剪辑台」，选择工程，再点片名。也可以从[剪辑台](http://127.0.0.1:7816/editor)点「＋ 添加成片」。
3. **导出。** 调整速度、字幕和镜头顺序，选择画幅，点「导出影片」。用「仅字幕」即可全程在本地完成。

还可以打开自带的《山口来信》，把第一镜的速度改为 **1.5 倍**，生成预览后收藏为「赶路」。在新工程里找到信使的角色卡，就能复用这段表演。

## 配置模型

**在 `unlimited-studio/.env` 配置。** 如果根目录还没有 `.env`，从 [.env.example](.env.example) 复制一份。仅填写需要的项，保存后重启工作台。已设置的进程环境变量优先。工作台从本机读取密钥，调用云端服务时将对应密钥发给服务商用于认证。请勿提交 `.env`。

```sh
test -f .env || cp .env.example .env
```

| 工作流 | 服务与配置 |
| --- | --- |
| 常规生成 | DeepSeek Flash 用 `DEEPSEEK_API_KEY`，GPT 用 `OPENROUTER_API_KEY`。先选模型，再按带图策略确认额外服务 |
| 图片创意动画 | 通过 OpenRouter 调用云端模型，配置 `OPENROUTER_API_KEY` |
| SVG 动效 | 基础模式使用预设。原版 Agent Skill 可选本地 Qwen3-VL、云端 GPT 或 DeepSeek。图层识别和编排可以分别选择 |
| 图片转 SVG | 本地 MLX Q8 用 `UNLIMITED_SVG_Q8_DIR` 指定已有模型目录。千帆服务用 `QIANFAN_API_KEY` |
| 自动骨骼 | 支持本地绑定。API 模式按所选服务配置 `OPENAI_API_KEY` 或 `OPENROUTER_API_KEY` |
| 配音 | 常规生成默认 Edge-TTS，无需密钥，需联网。MiniMax 用 `MINIMAX_API_KEY` 和 `MINIMAX_REGION` |

本地 Qwen3-VL 可用 `QWEN_VL_DIR` 指定模型目录。选择云端服务时，请逐项查看要发送的内容与费用提示。详见[模型准备、配置及发送范围](docs/models.md)。

## 从生成到工程

- **制作可修改的表演。** 在 SVG 动效中选择「原版 Agent Skill」。三个模型使用同一份 `take.json` 规范。Motion 在本地绑定、预览和导出。脚本校验失败时，原模型最多自动返修一次。[查看授权与修改流程](STUDIO.md#原版-agent-skill)
- **导入剪辑台。** Agent Skill 成片附带已校验的画稿、骨骼和动作，可调幅度、锁机位、收藏表演。其他成片作为独立视频片段导入，支持调速、字幕、配音和排序。删除生成视频不会破坏已导入的镜头。
- **选择画幅和背景。** 剪辑工程支持 16:9、9:16、3:4 和 1:1，合片时等比缩放并补边。SVG 动效支持内置场景、柔光棚拍、深色、山景及透明 WebM。分层全身人物支持发梢随动。

<details>
<summary><b>导入原画、编辑表演与配音</b></summary>

1. **选角色或导入原画。** 工作台自带三组角色与表演。导入 SVG 会调用 Motion 建立初始绑定。PNG、JPEG 由 Motion 在支持的 Metal 或 BF16 CUDA 环境中调用百度 Unlimited-SVG，首次使用可能需要下载权重。
2. **编排镜头。** 从表演库添加镜头，调整顺序、速度、动作幅度和摄像机。生成预览会按修改后的动作数据重新渲染。满意后可以把它命名收藏，在其他项目里复用。
3. **加台词并导出。** 每镜可以写一句字幕、选择配音。16:9 工程导出 1280 × 720、24 fps 的 H.264 MP4，内含 AAC 音轨和可选软字幕。导出记录保留每版影片和镜头参数清单。字幕轨可在播放器里切换。

**可选配音**

常规生成默认使用 Edge-TTS 晓伊，也可选 MiniMax。两者都需要联网，发送旁白前会逐项确认。Edge-TTS 无需配音密钥。

生成页和剪辑台共用 `MINIMAX_API_KEY` 与 `MINIMAX_REGION`。可在 Studio 根目录的 `.env` 中配置后重启。留空或 `cn` 使用中国区，国际站账户填 `intl`。剪辑台另用 `MINIMAX_VOICES_JSON` 配置音色，例如 `MINIMAX_VOICES_JSON='{"旁白":"your-voice-id"}'`。网页仅显示音色名称。选择配音并确认导出后，剪辑台才会把对应台词交给 MiniMax。若配音长于镜头，导出会指出镜号，可缩短台词或放慢镜头。

</details>

<details>
<summary><b>用本机接口接入自动化</b></summary>

`GET /api/library` 读取角色、表演、工程与导出记录。脚本与编辑器共用同一组 JSON 命令：

```http
POST /api/command
Content-Type: application/json

{"op":"export","id":"last-light","revision":1}
```

从工程读取当前 revision 再提交。返回的 task 可在 `GET /api/task/<task>` 查询，完成后从 `/media/<result.id>/film.mp4` 获取影片。项目参数和镜头清单位于同目录的 `project.json`。有台词时还可以取 `captions.srt`。

Unlimited Studio 负责保存素材、编排和交付。Unlimited Motion 负责把角色画稿、骨骼绑定和动作曲线渲染成可剪辑的镜头。当前每镜引用一位角色的一段表演，镜头之间以硬切拼接。

生成队列和成片列表分别由 `GET /api/jobs` 和 `GET /api/runs` 提供。使用最新工程版本向 `/api/command` 发送 `{"op":"add-generated","id":"last-light","revision":1,"run":"<成片 id>"}`，随后查询工程任务。导入检查已完成的成片和版本指纹，拒绝过期工程。生成媒体使用 `/generated/`，工程媒体仍使用 `/media/`。

</details>

[使用手册](STUDIO.md) · [模型与授权](docs/models.md) · [版本与联调](docs/validation.md) · [第三方组件](THIRD_PARTY_NOTICES.md) · [许可证](LICENSE)
