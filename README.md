![Unlimited Studio · 生成动画与修改分镜。](docs/brand/cover.png)

**Unlimited Studio** 是一款运行在本机的动画工作台。你可以从一句话、一张图片或一份 SVG 开始，生成带配音和字幕的短片，在作品库里回看和修改分镜。

[**安装启动 →**](#打开工作台) · [本地示例](#先试一段本地动画) · [模型配置](#配置模型) · [手册](STUDIO.md)

**山口来信** · [观看两镜成片](examples/last-light.mp4) / 信使穿过山口，旅人停步问好。

## 打开工作台

推荐 Python 3.12、Node.js 24、Chrome 或 Chromium、FFmpeg 和 FFprobe。工作台需要 [Unlimited Motion 接口 v1](https://github.com/unlimited-design/unlimited-motion/blob/main/docs/engine.md)。若系统没有 librsvg，工作台会使用依赖中的 resvg-py。

**已有双仓源码包**　解压后将 `unlimited-studio/` 和 `unlimited-motion/` 放在同一目录。进入 `unlimited-studio/`，跳到下方的「安装和启动」。

**从 Git 安装**　以下命令会克隆两个公开仓库，并将 Motion 固定在[通过联调的提交](docs/validation.md)。如果两个仓库已并排放置，在 Studio 根目录运行最后一条检查命令即可。

```sh
(
  set -e
  MOTION_REF="${MOTION_REF:-1c836ef54959a989c9a089273dbd77154c5ccb5b}"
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

启动后打开 [新建生成](http://127.0.0.1:7816/create)。工作台优先查找同级的 `unlimited-motion-core`，其次查找 `unlimited-motion`。设置 `UNLIMITED_MOTION_ROOT` 时仅使用该目录。生成记录和成片默认保存在 `~/.unlimited-studio/`，可用 `UNLIMITED_STUDIO_HOME` 更改。

## 先试一段本地动画

1. **生成。** 打开 [SVG 动效](http://127.0.0.1:7816/create?mode=svg)，选取 Motion 仓库中的 [compass.svg](https://github.com/unlimited-design/unlimited-motion/blob/main/assets/cast/compass.svg)。主体选「物品」，用基础模式的「小跳后落地」预设。导入现成 SVG 无需模型密钥。
2. **回看。** 任务完成后点「在作品库查看」，或打开[作品库](http://127.0.0.1:7816/library)选择作品。
3. **下载。** MP4 和透明 WebM 均可直接下载。基础模式使用已有 SVG 时，全程无需云端服务。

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
| 配音 | 常规生成和填写台词的 Q 版人像默认用在线 Edge-TTS，无需密钥。MiniMax 用 `MINIMAX_API_KEY` 和 `MINIMAX_REGION` |

**制作多镜头讲解视频**可在「常规生成 → 带图策略」选择「Q 版讲解员 · SVG 口型同步」。上传单人正面照，授权绘制，确认造型后填写主题。默认 GPT 编导与 Edge-TTS 晓伊只需配置 `OPENROUTER_API_KEY`。讲解员默认在左侧全程出镜，占画面宽度的 30%。可以调整位置、宽度、出镜范围和表情。选择「保存造型到此浏览器」后可在下次复用。

在「图片创意动画 → 剪纸动画 → Q 版人像」确认画稿后，填入角色台词即可生成带配音的 12 秒短片。Motion 在本机根据语音驱动 SVG 的嘴唇、下巴和眉毛。留空台词可保留无声动画。

本地 Qwen3-VL 可用 `QWEN_VL_DIR` 指定模型目录。选择云端服务时，请逐项查看要发送的内容与费用提示。详见[模型准备、配置及发送范围](docs/models.md)。

## 在作品库修改分镜

选择常规生成的作品，点「播放此镜」检查单个镜头。点「修改此镜」后选择一种修改方式。

| 需要调整的内容 | 操作 |
| --- | --- |
| 讲解内容或声音 | 选「台词与配音」，修改本镜台词或切换音色。授权后只重配这一镜，更新字幕和时间轴。开启口型同步的 Q 版讲解员会根据新配音重新驱动五官 |
| 字幕文字 | 选「仅改字幕」。保留原声和口型，在本机替换字幕。清空文本可隐藏本镜字幕 |
| 图解或背景 | 选「精修画面」，写明修改要求并授权 OpenRouter。保留原台词、配音和时长 |

点「生成新版本」后可在本镜查看进度，完成后点「查看新版本」。未修改的镜头沿用原来的画面代码和配音，整片在本机重新合成，原片仍可访问。原图运镜与自动步态支持台词和字幕修改。可用功能取决于是否保留了分镜和音频等源文件。

SVG 动效可在生成阶段选择画幅、背景和动作。「原版 Agent Skill」按 Motion 的动作规范生成脚本，支持确认前预览和返修。[查看授权与修改流程](STUDIO.md#原版-agent-skill)

旧版工程数据仍保存在本机。在「作品库 → 历史导出」可下载过去导出的 MP4。旧工程无法继续编辑。

[使用手册](STUDIO.md) · [模型与授权](docs/models.md) · [版本与联调](docs/validation.md) · [第三方组件](THIRD_PARTY_NOTICES.md) · [许可证](LICENSE)
