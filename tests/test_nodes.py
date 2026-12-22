"""Offline integration checks with the installed ComfyUI API. No server required."""

import asyncio
import base64
import importlib.util
import json
import os
import sys
import unittest
import wave
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CORE = Path(os.environ["COMFYUI_ROOT"]) if "COMFYUI_ROOT" in os.environ else ROOT.parents[1]
if not (CORE / "comfy_api").is_dir():
    raise unittest.SkipTest("Set COMFYUI_ROOT to test against ComfyUI")
sys.path.insert(0, str(CORE))

import torch
from comfy_api.latest import InputImpl, Types
from PIL import Image


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


plugin = load("tela_test_plugin", ROOT / "__init__.py")
SPLITTER = CORE / "custom_nodes" / "comfyui-AICG3D" / "aicg3d" / "prompt_split.py"


class NodeTests(unittest.TestCase):
    def test_v3_registration(self):
        extension = asyncio.run(plugin.comfy_entrypoint())
        nodes = asyncio.run(extension.get_node_list())
        self.assertEqual([n.GET_SCHEMA().node_id for n in nodes], ["AIGC3D_TelaSegments", "AIGC3D_TelaVideo"])
        self.assertEqual(tuple(nodes[0].OUTPUT_IS_LIST), (True, True, True))
        self.assertEqual(tuple(nodes[1].RETURN_TYPES), ("VIDEO",))

    @unittest.skipUnless(SPLITTER.exists(), "Install comfyui-AICG3D to check the optional bridge")
    def test_real_prompt_split_and_example(self):
        graph = json.loads((ROOT / "examples/segments.api.json").read_text(encoding="utf-8"))
        split = load("test_aicg3d_split", SPLITTER).NODE_CLASS_MAPPINGS[graph["1"]["class_type"]]()
        params = graph["1"]["inputs"]
        _, segments = split.run(**params)
        bridge = plugin.TelaSegments.execute
        prompts, seconds, seeds = bridge(segments, 0, 5, 42).result
        self.assertEqual(seconds, [3, 4])
        self.assertEqual(seeds, [42, 43])
        self.assertTrue(all(params["global_text"] in p for p in prompts))
        self.assertEqual(bridge(segments, 2, 5, 42).result, ([prompts[1]], [4], [43]))
        with self.assertRaises(ValueError):
            bridge(segments, 3, 5, 42)
        for mode, expected in [("不改动", 7), ("固定值", 5)]:
            _, segments = split.run(**{**params, "seconds_mode": mode})
            self.assertEqual(bridge(segments, 1, 7, 42)[1], [expected])

    def test_media_and_video_roundtrip(self):
        images = torch.stack([torch.zeros(32, 64, 3, device="cuda"), torch.ones(32, 64, 3, device="cuda")])
        source = InputImpl.VideoFromComponents(Types.VideoComponents(images=images, frame_rate=Fraction(24)))
        audio = {"waveform": torch.zeros(1, 2, 800, device="cuda"), "sample_rate": 16000}

        def render(payload, destination, **kwargs):
            self.assertEqual(payload["prompt"], "<Picture 2> <Video 1> <Audio 1>")
            self.assertEqual(payload["size"], "960x544")
            self.assertNotIn("frames", payload)
            self.assertNotIn("steps", payload)
            self.assertNotIn("cfg", payload)
            self.assertEqual(payload["images"], [payload["first-frame"], payload["last-frame"]])
            for uri, value in zip(payload["images"], (0, 255)):
                with Image.open(BytesIO(base64.b64decode(uri.split(",")[1]))) as image:
                    self.assertEqual(image.getpixel((0, 0)), (value,) * 3)
            with wave.open(BytesIO(base64.b64decode(payload["audios"][0].split(",")[1]))) as wav:
                self.assertEqual((wav.getnchannels(), wav.getframerate(), wav.getnframes()), (2, 16000, 800))
            destination.write(base64.b64decode(payload["videos"][0].split(",")[1]))

        with patch.object(plugin.video, "render_video", side_effect=render):
            video = plugin.TelaVideo.execute("@图片2 @视频1 @音频1", 960, 544, 3, 42, "generate",
                ref_images=images, ref_video=source, ref_audio=audio, first_frame=images, last_frame=images)[0]
        self.assertEqual(video.get_frame_count(), 2)
        self.assertEqual(video.get_dimensions(), (64, 32))
        self.assertEqual(video.get_frame_rate(), 24)
