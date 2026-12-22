import base64
import wave
from io import BytesIO

import torch
from PIL import Image
from comfy_api.latest import Types


def _uri(mime, buffer):
    return f"data:{mime};base64," + base64.b64encode(buffer.getbuffer()).decode("ascii")


def _png(frame):
    buffer = BytesIO()
    pixels = frame.detach().mul(255).round_().clamp_(0, 255).to(device="cpu", dtype=torch.uint8)
    Image.fromarray(pixels.numpy()).save(buffer, format="PNG")
    return _uri("image/png", buffer)


def _wav(waveform, sample_rate):
    buffer = BytesIO()
    pcm = waveform.detach().clamp(-1, 1).mul_(32767).round_().to(device="cpu", dtype=torch.int16)
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(pcm.shape[0])
        audio.setsampwidth(2)
        audio.setframerate(sample_rate)
        audio.writeframes(pcm.T.contiguous().numpy().tobytes())
    return _uri("audio/wav", buffer)


def encode_media(ref_images=None, ref_video=None, ref_audio=None, first_frame=None, last_frame=None):
    fields = {}
    if ref_images is not None:
        fields["images"] = [_png(frame) for frame in ref_images]
    if ref_video is not None:
        buffer = BytesIO()
        ref_video.save_to(buffer, format=Types.VideoContainer.MP4, codec=Types.VideoCodec.H264)
        fields["videos"] = [_uri("video/mp4", buffer)]
    if ref_audio is not None:
        fields["audios"] = [_wav(track, ref_audio["sample_rate"]) for track in ref_audio["waveform"]]
    if first_frame is not None:
        fields["first-frame"] = _png(first_frame[0])
    if last_frame is not None:
        fields["last-frame"] = _png(last_frame[-1])
    return fields
