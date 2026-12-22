# ComfyUI-AIGC3D-Tela

通过本机 [Tela](https://github.com/sfumato-ai/tela) 的 `tela serve` 生成 MiniMax H3 视频，输出 ComfyUI 标准 `VIDEO`。可以独立使用，也可以复用[短剧工作台 comfyui-AICG3D](https://github.com/JGRFW/comfyui-AICG3D) 的剧本和素材。两个插件分别安装，不互相导入，不需要上游的 `tela-comfyui` 节点包。

[安装与自检](#安装与自检) · [分段和素材](#和-aicg3d-对齐) · [参数与排障](#参数与排障) · [RelayVSR](#relayvsr-视频超分) · [开发与验证](#开发与验证)

## 安装与自检

### 1. 先安装节点扩展

使用带 `comfy_api.latest` 和原生视频节点的 ComfyUI（对照版本 0.49.3）。在 **ComfyUI 根目录**打开 PowerShell，首次安装：

```powershell
git clone https://github.com/flora-ari/ComfyUI-AIGC3D-Tela.git custom_nodes/ComfyUI-AIGC3D-Tela
```

也可以下载 ZIP 解压。确保 `custom_nodes/ComfyUI-AIGC3D-Tela/__init__.py` 和 `web/` 在同一级，不要多套一层目录。重启 ComfyUI，刷新画布，搜索分类 `AIGC3D/Tela`。应有 **Tela · 视频生成** 和 **Tela · AICG3D 分段桥接**。发布目录包含编译好的 JS，使用者不需要 Node.js，也不用更换 PyTorch。

**启动白名单**：如果启动器启用了 `--disable-all-custom-nodes`，请把实际目录名 `ComfyUI-AIGC3D-Tela` 追加到已有 `--whitelist-custom-nodes` 名单，保留原条目。分段工作流还需要 `comfyui-AICG3D`。目录名必须逐字匹配；从 GitHub ZIP 解压得到的 `-main` 后缀也会影响匹配。不要为装一个插件关闭整个白名单。安装与服务就绪是两件事：没有运行 Tela 也应能看到两个节点。

已用 Git 安装的用户在 ComfyUI 根目录更新，不要重复克隆：

```powershell
git -C custom_nodes/ComfyUI-AIGC3D-Tela pull --ff-only
```

### 2. 在本机启动 GPU 推理服务

按 [Tela 官方安装说明](https://github.com/sfumato-ai/tela#readme) 准备受支持的 NVIDIA GPU、Tela 和匹配的 H3 权重。视频生成由独立的 **C++ / CUDA 引擎**执行，不是 ComfyUI 的 PyTorch 采样器。模型、量化、LoRA 和显存策略在服务端设置。扩展不安装引擎、不下载模型、不拉起服务。引擎及模型适用各自许可。

在独立终端启动服务并保持运行。以下是 Ref2VA 示例，把检查点改成已安装、可由 Tela 解析的名称或路径：

```powershell
tela serve --checkpoint minimax-h3-ref2va-int4.safetensors --port 8765
```

在另一个终端检查服务就绪状态。能连通不等于模型已经成功出片：

```powershell
Invoke-RestMethod http://127.0.0.1:8765/readyz
```

### 3. 先跑一条短片

下载 [单段画布示例](examples/tela-video.json) 后拖入 ComfyUI，或者手动连接 **Tela · 视频生成** 的 `video` 到 **Save Video** 的 `video`。示例为 960×544、3 秒、种子 42、生成音频。检查提示词和模型后再运行，视频由 `Save Video` 保存到 `output/video/`。只放生成节点而不接输出节点不会执行。

只访问 `127.0.0.1:8765`，不使用代理、不跟随重定向。自定义端口时，在启动 **ComfyUI** 前设置环境变量 `AIGC3D_TELA_PORT`，并与服务端 `--port` 一致。若启用认证，给 ComfyUI 进程设置与服务相同的 `TELA_API_KEY`，不要把密钥写进工作流。无需 `--allow-local-paths`。协议对照 [Tela 1e3c35d](https://github.com/sfumato-ai/tela/blob/1e3c35d16d03945dd45a3a17facdb3b87eabf5b2/docs/cli.md)。

## 和 AICG3D 对齐

注意拼写：扩展节点 ID 以 `AIGC3D_Tela` 开头，短剧工作台实际使用 `AICG3D_`。不要改名或覆盖对方节点。

- **只用第一段**：`AICG3D_H3PromptSegmentSplit` 的「段1提示词」直接接 `AIGC3D_TelaVideo.prompt`。秒数和种子在生成节点设置。
- **指定段或整篇**：把同一解析节点的「全部分段」（输出序号 1，`AICG3D_PROMPT_SEGMENTS`）接 **Tela · AICG3D 分段桥接** 的 `prompt_segments`。把桥接的 `prompt / seconds / seed` 分别连到生成节点的同名输入。若控件没有插口，右键将对应控件转为输入。`segment_index=1` 表示第 1 段，`0` 表示全部，先用单段检查成本。桥接只读 `len()`、`text_for(n)`、`seconds_for(n)`，不重复拼全局提示词。上游选择「不改动」时取 `fallback_seconds`。种子为 `seed_start + 段号 − 1`，因此单独重跑第 2 段与批量第 2 段种子一致。
- **素材**：资源库 `media_bundle` 接 `AICG3D_H3MediaSplitter`，将标准 `image_1 / video_1 / audio_1` 按需接 `ref_images / ref_video / ref_audio`。多张图先合成 IMAGE 批次，按批次顺序编号。`@图片2`、`@视频1`、`@音频1` 会转成 `<Picture 2>`、`<Video 1>`、`<Audio 1>`；标签只标号，不会自动去资源库取素材。首尾帧用支持该模式的 FL2VA 服务，`first_frame` 取批次首张、`last_frame` 取末张。

[两段示例](examples/segments.api.json) 是 **API 格式的 prompt 对象**，不是带画布布局的工作流。示例按顺序生成 3 秒和 4 秒两条视频，种子 42、43。列表由 ComfyUI 逐项执行；并非一个连续镜头，不自动继承前段尾帧，也不做整片拼接。不能将 `VIDEO` 直接接到主插件要求 `MINIMAX_H3_SEQUENCE_SEGMENT` 的最终合成入口。主插件的 `h3_bundle`、模型补丁和采样器不会传入 Tela。

**分段与参考图不是一一对应的。** `ref_images` 接的是同一段的多张图片，不是每段一张。单个 IMAGE 批次配 `segment_index=0` 时，各段共用整个批次。若各段素材不同，请逐段指定段号并切换素材，或每段使用独立的生成分支；不要把各段的参考图直接拼成一批。段内有 `[Shot 1]` 等标签时，解析器选择「分隔线 ---」，只在段与段之间放单独一行 `---`，同时确认上游 `max_segments` 没有限制到 1。

**六图示例**：用 Ref2VA 服务，将六张同尺寸图片依次用 ImageBatch 合成一个批次，按 `<Picture 1>` 到 `<Picture 6>` 引用。可设 `width=320`、`height=192`、`seconds=11`、`seed=27140100`、`steps=20`、`cfg=1`、`audio=generate`。节点不替换模型、不改尺寸，也不把秒数转换成帧数。上游 [H3 几何规则](https://github.com/sfumato-ai/tela/blob/1e3c35d16d03945dd45a3a17facdb3b87eabf5b2/native/src/models/h3/geometry.cpp) 要求显式宽高均为 32 的正整数倍，多帧按 `17k+5` 向上对齐。以 24 fps 为例，11 秒对应 264 帧，计算可能对齐到 277 帧。剪辑请读取返回 MP4 的实际帧数、帧率和音轨，不要假设固定长度。服务拒绝的参数会显示报错，支持的输入组合、显存需求取决于引擎与检查点。

## 参数与排障

右键 **Tela · 视频生成**，在「Tela · 视频尺寸」里交换宽高或选择横竖屏预设。任一尺寸已连线时菜单禁用，请改上游数值。前端只修改现有控件，不参与计算。

| 生成参数 | 默认值 | 用法 |
| --- | --- | --- |
| `prompt` / `negative_prompt` | 空 | 正向描述 / 可选负向描述；负向对应 `prompt-neg` |
| `width` × `height` | 960 × 544 | 像素；竖屏可用 544 × 960 |
| `seconds` | 5 | 请求时长，实际帧数和帧率由服务决定 |
| `seed` | 42 | 0 随机，正数指定种子；桥接连线覆盖手填值 |
| `audio` | `generate` | `none` 静音；`forced` 要求一条可用的驱动音轨 |
| `steps` / `cfg` | 0 / 0 | 各自为 0 时省略，沿用服务端设置 |
| `timeout_s` | 1800 | 每段任务的等待秒数，含排队；单次网络操作也可能先超时 |

每次排队都会重新提交，因为服务端模型可以独立改变。图片、视频、音频分别编码为 PNG、MP4、PCM WAV，以 data URI 传给本机服务。下载的压缩视频保存在内存中，多段会累积占用。中断或失败时会尝试清理已知的本次任务；网络阻塞期间不能立即中断，能否停止运行中的任务取决于服务端。

| 现象 | 检查方法 |
| --- | --- |
| 只看到 `TelaVideoRender` | 那是上游节点。检查本插件的目录层级、启动日志和 `web/`，再刷新画布。 |
| 连接被拒绝或 401 | 核实 `tela serve` 正在同机运行；核对端口和进程环境里的密钥。 |
| HTTP 413 / 内存不足 | 先裁短参考视频、减小素材，或分批处理。默认 256 MiB 请求上限包含 Base64 开销。 |
| CUDA 显存不足 | 两个进程共享显卡，先用短片、小尺寸和单一生成分支。不要同时加载两套 H3 再做超分。 |
| 各段文字都相同 | 确认使用了「全部分段」而非「段1提示词」，三个桥接输出分别连线。 |

## RelayVSR 视频超分

**主插件已有此功能**。在 AICG3D 自有段落链，用「AICG3D H3 最终合成 · 高清成片」（`AICG3D_H3FinalSequenceUpscale`），启用 `relay_vsr_enabled`。只做超分时关闭 `second_pass` 和其他修复引擎。模型放 `models/diffusion_models/RelayVSR/`，对应 Flash VAE 放 `models/vae/RelayVSR/`，同为 x2 或同为 x4。`relay_vsr_detail` 可从 0.5 开始。此路径保留原音轨并按时间窗口处理。

**Tela 输出不需要 H3 加载器**。对短片使用原生节点，避免为超分再次加载 H3：

1. `Tela · 视频生成.video` 接 `GetVideoComponents.video`。拆出的 `images` 同时接 `RelayVSRConditioning.images` 和 `VSRDecode.images`，不要预先放大。
2. 用 `UNETLoader` 载入 RelayVSR，`MODEL` 同时接 `RelayVSRConditioning.model` 和 `KSampler.model`。条件节点的 `positive` 接 KSampler 的正、负两路，`latent` 接 `latent_image`。对照主插件使用 1 步、CFG 1、euler、simple、denoise 1。
3. `KSampler` 的 `LATENT` 接 `VSRDecode.samples`，用 `VAELoader` 加载配套 Flash VAE 接 `vae`，`detail=0.5`。解码图像接 `CreateVideo.images`，原 `fps`、`audio` 旁路接回 `CreateVideo`，输出接 `SaveVideo`。无声源可不接音频。原生拆帧路径会解码整段，先用短片检查显存、帧数与音画同步。

## 开发与验证

`segments.py` 只适配主插件公开的分段对象。`video.py` 负责 V3 节点与请求组装，`media.py` 负责媒体转换，`tela_client.py` 只用标准库管理本机异步任务。`src/` 是 TypeScript 源码，修改后请同步生成 `web/`，不要直接改编译产物。

在扩展根目录，用 **ComfyUI 自带的 CUDA 版 Python** 运行测试。若扩展不在 `custom_nodes`，先设置 `COMFYUI_ROOT` 为包含 `comfy_api` 的目录。媒体测试用 CUDA 张量；缺少主插件时跳过分段集成测试。以下示例中 `python` 指对应环境的解释器。

```powershell
python -B -m unittest discover -s tests -v
```

前端开发使用现代 Node.js 和 npm，安装锁定的开发依赖后构建、测试：

```powershell
npm ci
```

```powershell
npm run build
```

```powershell
npm test
```

测试在随机回环端口启动临时模拟服务，只传输合成媒体，结束后关闭，不会连接真实引擎。用六张 768×768 图验证批次顺序、请求参数，再用带声音的短 MP4 检查原生保存、解码和实际帧率。测试不验证 H3 成片效果或超分画质。
