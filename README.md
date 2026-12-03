# Unlimited Studio

用同一个角色拍第二部片时，可以从上一部留下的表演开始。Unlimited Studio 把角色、表演和剪辑工程分别保存。角色保留画稿与绑定，表演记录它在场景里怎样走、停、看和伸手。剪辑工程可以引用同一段表演，再调整节奏、机位和台词。

[观看《山口来信》示例成片](examples/last-light.mp4)

示例有两个镜头。信使穿过山口，切到旅人停步招手。打开工程，把第一镜的速度改为 1.5 倍，生成预览并收藏为「赶路」。新建一部片子，在信使的角色卡里选「赶路」，就能带走这段表演。原来的表演和已经导出的影片各自保留。

## 打开工作台

需要 Python 3.10+、FFmpeg（含 ffprobe）和 [Unlimited Motion](https://github.com/unlimited-design/unlimited-motion)。两个仓库放在同一目录，Studio 会找到旁边的引擎。在 macOS 可以双击 `Open Studio.command`。开发环境也可以这样启动：

```sh
git clone https://github.com/unlimited-design/unlimited-motion.git
git clone https://github.com/unlimited-design/unlimited-studio.git
cd unlimited-studio
python3 studio.py --open
```

默认地址为 `http://127.0.0.1:7816`。已在其他目录安装 Motion 时，用 `UNLIMITED_MOTION_ROOT` 指向它。工程、角色原稿、绑定和历次导出默认存放在 `~/.unlimited-studio/`，可用 `UNLIMITED_STUDIO_HOME` 指定工作目录。

## 从角色到成片

1. **选角色或导入原画。** 工作台自带三组角色与表演。导入 SVG 会调用 Motion 建立初始绑定。PNG、JPEG 由 Motion 在支持的 Metal 或 BF16 CUDA 环境中调用百度 Unlimited-SVG，首次使用可能需要下载权重。
2. **编排镜头。** 从表演库添加镜头，调整顺序、速度、动作幅度和摄像机。生成预览会按修改后的动作数据重新渲染。满意后可以把它命名收藏，在其他项目里复用。
3. **加台词并导出。** 每镜可以写一句字幕、选择配音。导出生成 1280 × 720、24 fps 的 H.264 MP4，内含 AAC 音轨和可选软字幕。导出记录保留每版影片和镜头参数清单。字幕轨可在播放器里切换。

## 可选配音

启动进程从环境变量 `MINIMAX_API_KEY` 读取凭据，从 `MINIMAX_VOICES_JSON` 读取名称到 voice ID 的 JSON 映射，例如 `{"旁白":"your-voice-id"}`。中国区为默认端点，国际站账户可设置 `MINIMAX_REGION=intl`。网页仅显示音色名称。只有为台词选定音色并确认导出时，Studio 才会把对应台词交给 MiniMax。若配音长于镜头，导出会指出镜号，可缩短台词或放慢镜头。

## 接入自动化

`GET /api/library` 读取角色、表演、工程与导出记录。脚本与编辑器共用同一组 JSON 命令：

```http
POST /api/command
Content-Type: application/json

{"op":"export","id":"last-light","revision":1}
```

从工程读取当前 revision 再提交。返回的 task 可在 `GET /api/task/<task>` 查询，完成后从 `/media/<result.id>/film.mp4` 获取影片。项目参数和镜头清单位于同目录的 `project.json`。有台词时还可以取 `captions.srt`。

Unlimited Studio 负责保存素材、编排和交付。Unlimited Motion 负责把角色画稿、骨骼绑定和动作曲线渲染成可剪辑的镜头。当前每镜引用一位角色的一段表演，镜头之间以硬切拼接。
