import re
from io import BytesIO

from comfy import model_management, utils
from comfy_api.latest import InputImpl, io

from .media import encode_media
from .tela_client import render_video


_TAGS = {"图片": "Picture", "图像": "Picture", "视频": "Video", "音频": "Audio"}


def _prompt(text):
    return re.sub(r"@(图片|图像|视频|音频)\s*([0-9]+)", lambda m: f"<{_TAGS[m[1]]} {m[2]}>", text)


class TelaVideo(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="AIGC3D_TelaVideo",
            display_name="Tela · 视频生成",
            category="AIGC3D/Tela",
            description="通过本机 tela serve 生成视频。模型由服务端选择，输出接原生 Save Video。",
            inputs=[
                io.String.Input("prompt", default="", multiline=True, dynamic_prompts=False),
                io.Int.Input("width", default=960, min=1, max=16384, step=32),
                io.Int.Input("height", default=544, min=1, max=16384, step=32),
                io.Float.Input("seconds", default=5.0, min=0.1, max=120, step=0.1),
                io.Int.Input("seed", default=42, min=0, max=0xFFFFFFFF, control_after_generate=io.ControlAfterGenerate.fixed,
                             tooltip="0 由 Tela 随机选择，正数固定种子。"),
                io.Combo.Input("audio", options=["generate", "none", "forced"], default="generate"),
                io.String.Input("negative_prompt", default="", multiline=True, dynamic_prompts=False, optional=True),
                io.Int.Input("steps", default=0, min=0, max=1000, optional=True, tooltip="0 沿用服务端设置。"),
                io.Float.Input("cfg", default=0.0, min=0, max=100, step=0.1, optional=True, tooltip="0 沿用服务端设置。"),
                io.Int.Input("timeout_s", default=1800, min=1, max=86400, optional=True, advanced=True),
                io.Image.Input("ref_images", optional=True, tooltip="批次中的图像依次对应 <Picture 1>、<Picture 2>…"),
                io.Video.Input("ref_video", optional=True),
                io.Audio.Input("ref_audio", optional=True),
                io.Image.Input("first_frame", optional=True, tooltip="取输入批次的第一张。"),
                io.Image.Input("last_frame", optional=True, tooltip="取输入批次的最后一张。"),
            ],
            outputs=[io.Video.Output(display_name="video")],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        # The server checkpoint can change without a graph edit.
        return float("nan")

    @classmethod
    def execute(cls, prompt, width, height, seconds, seed, audio, negative_prompt="", steps=0, cfg=0.0,
                timeout_s=1800, ref_images=None, ref_video=None, ref_audio=None, first_frame=None, last_frame=None):
        if audio not in ("generate", "none", "forced"):
            raise ValueError("audio 只能是 generate、none 或 forced")
        payload = {"prompt": _prompt(prompt), "size": f"{width}x{height}", "seconds": seconds, "seed": seed, "audio": audio}
        if negative_prompt:
            payload["prompt-neg"] = _prompt(negative_prompt)
        if steps:
            payload["steps"] = steps
        if cfg:
            payload["cfg"] = cfg
        payload.update(encode_media(ref_images, ref_video, ref_audio, first_frame, last_frame))
        video = BytesIO()
        render_video(payload, video, progress=utils.ProgressBar(100).update_absolute,
                     check_interrupt=model_management.throw_exception_if_processing_interrupted, timeout_s=timeout_s)
        video.seek(0)
        return io.NodeOutput(InputImpl.VideoFromFile(video))
