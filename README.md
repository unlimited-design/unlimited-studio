![Unlimited Studio · 从一句话、一张图，到一部动画。](docs/brand/cover.png)

[Unlimited Design](https://github.com/unlimited-design)　/　**Studio** · [Motion](https://github.com/unlimited-design/unlimited-motion) · [Bench](https://github.com/unlimited-design/motion-bench)　　 [![Studio 与 Motion 联调](https://github.com/unlimited-design/unlimited-studio/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/unlimited-design/unlimited-studio/actions/workflows/ci.yml)

**Unlimited Studio** 是在浏览器里使用的动画工作台。让一枚指南针跳起来，让画中的人追着蝴蝶看，或请一位 Q 版讲解员讲清月相变化。成片保存在本机，常规作品可以逐镜修改。

[**安装启动 →**](#打开工作台) · [无需密钥的示例](#先试一段本地动画) · [模型配置](#配置模型) · [Q 版讲解员](#让角色开口讲解) · [作品库](#在作品库修改分镜)

| [月亮为什么会变弯？](docs/media/moon.mp4) | [指南针小跳](docs/media/compass.mp4) | [梅下追蝶](docs/media/plum.mp4) |
| :---: | :---: | :---: |
| [![讲解员与月相图解](docs/media/moon.webp)](docs/media/moon.mp4) | [![指南针在山谷中起跳、落地](docs/media/compass.webp)](docs/media/compass.mp4) | [![红梅花窗里的 Q 版人物追蝶微笑](docs/media/plum.webp)](docs/media/plum.mp4) |
| Q 版讲解员 · 10 秒 | SVG 动效 · 3 秒 | 剪纸动画 · 12 秒 |

点预览看完整 MP4。指南针由工作台直接生成。月相和剪纸采用原创角色造型，在本地调用 Studio 渲染器制作，月相图解使用手写分镜。两条人物样片都没有配音。

[![Studio 新建生成，左侧选择 SVG 预设，右侧回看成片](docs/media/create.png)](docs/media/compass.mp4)

**再看一段双镜头动画**　[《山口来信》 · 17 秒](examples/last-light.mp4)　信使穿过山口，旅人停步问好。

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

1. **选素材。** 打开 [新建生成 → SVG 动效](http://127.0.0.1:7816/create?mode=svg)，导入 Motion 仓库的 [assets/cast/compass.svg](https://github.com/unlimited-design/unlimited-motion/blob/main/assets/cast/compass.svg)。
2. **选动作。** 动效编排选「基础模式」，主体选「器物」，动作选「小跳后落地」。要复现上面的样片，选择 16:9、3 秒、轻快配乐和山景色调。
3. **生成并下载。** 点「在本机生成预设动效 · MP4」，完成后在任务队列回看，或到[作品库](http://127.0.0.1:7816/library)下载。选透明背景时导出 WebM。

安装完成后，以上流程无需密钥或模型权重。想自己描述动作，可以换用[原版 Agent Skill](STUDIO.md#原版-agent-skill)，再选本地 Qwen3-VL 或云端模型。

## 配置模型

**在 `unlimited-studio/.env` 配置。** 如果根目录还没有 `.env`，从 [.env.example](.env.example) 复制一份。仅填写需要的项，保存后重启工作台。已设置的进程环境变量优先。工作台从本机读取密钥，调用云端服务时将对应密钥发给服务商用于认证。请勿提交 `.env`。

```sh
test -f .env || cp .env.example .env
```

| 想做什么 | 在本机完成的部分 | 何时需要联网 |
| --- | --- | --- |
| 导入 SVG 做动效 | 基础预设、渲染、导出。也可以用已安装的 Qwen3-VL 编排 | 选择 GPT 或 DeepSeek 时，按界面提示授权 |
| 图片转 SVG | Apple Silicon 可用已安装的 MLX Q8，路径填 `UNLIMITED_SVG_Q8_DIR` | 选择千帆时填 `QIANFAN_API_KEY`。插画预处理另行授权 |
| 常规生成 | 渲染、合成、仅改字幕 | GPT 编导用 `OPENROUTER_API_KEY`，DeepSeek 用 `DEEPSEEK_API_KEY`。带图策略可能需要额外服务 |
| 图片创意动画 | 画稿确认后的动画渲染 | 通过 OpenRouter 生成，填 `OPENROUTER_API_KEY` |
| 自动骨骼 | 本地绑定 | 使用 API 识别时按服务填 `OPENAI_API_KEY` 或 `OPENROUTER_API_KEY` |
| 角色配音 | 根据语音驱动 SVG 五官 | 默认 Edge-TTS 在线合成，免密钥。MiniMax 使用 `MINIMAX_API_KEY` 和 `MINIMAX_REGION` |

本地 Qwen3-VL 可用 `QWEN_VL_DIR` 指定模型目录。选择云端服务时，请逐项核对外发内容和费用。[模型准备与授权范围](docs/models.md)

## 让角色开口讲解

想让同一个人讲完多个镜头，在**常规生成 → 带图策略**里选「Q 版讲解员 · SVG 口型同步」。默认组合是 OpenRouter GPT 和 Edge-TTS 晓伊，只需填写 `OPENROUTER_API_KEY`。

1. 上传已获授权的单人正面照，确认发送范围，生成并预览造型。满意后点「确认使用此讲解员」，还可以把造型保存在当前浏览器。
2. 输入主题。讲解员默认全程在左侧出镜，占画面宽度的 30%。位置、宽度、出镜范围和表情均可调整。
3. 确认编导和配音服务后生成。Studio 复用确认的造型，[Motion](https://github.com/unlimited-design/unlimited-motion#驱动-svg-人像说话) 按配音和逐镜时间轴驱动嘴唇、下巴与眉毛。

可以用这段提示词尝试月相主题。生成的画面会随模型和输入变化。

> 给小学生讲讲月亮为什么会变弯。第一镜展示一弯新月，解释月光来自太阳。第二镜依次点亮蛾眉月、上弦月和满月，说明我们看到的亮面怎么变化。讲解员始终在左边，图解放在右边。

只想让角色说一句话，可以打开**图片创意动画 → 剪纸动画 → Q 版人像**。确认画稿后选「红梅花窗」「追蝶微笑」，填入台词即可生成带配音的 12 秒短片。留空台词则生成无声动画。

## 在作品库修改分镜

[![作品库里只修改第一镜字幕，第二镜保持原样](docs/media/library.png)](docs/media/library.png)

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
