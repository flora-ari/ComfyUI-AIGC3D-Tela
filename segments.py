from comfy_api.latest import io


class TelaSegments(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="AIGC3D_TelaSegments",
            display_name="Tela · AICG3D 分段桥接",
            category="AIGC3D/Tela",
            description="接分段提示词解析的「全部分段」。将三个输出分别连到视频生成的对应输入。",
            inputs=[
                io.Custom("AICG3D_PROMPT_SEGMENTS").Input("prompt_segments"),
                io.Int.Input("segment_index", default=1, min=0, tooltip="从 1 开始，0 表示逐段生成全部视频。"),
                io.Float.Input("fallback_seconds", default=5.0, min=0.1, max=120, step=0.1,
                               tooltip="上游选择「不改动」时使用的秒数。"),
                io.Int.Input("seed_start", default=42, min=1, max=0xFFFFFFFF, tooltip="第 1 段的种子，每段递增 1。"),
            ],
            outputs=[
                io.String.Output(display_name="prompt", is_output_list=True),
                io.Float.Output(display_name="seconds", is_output_list=True),
                io.Int.Output(display_name="seed", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, prompt_segments, segment_index, fallback_seconds, seed_start):
        count = len(prompt_segments)
        if not count or not 0 <= segment_index <= count:
            raise ValueError(f"分段解析结果共 {count} 段，无法读取第 {segment_index} 段，请检查剧本和段号。")
        indices = range(1, count + 1) if segment_index == 0 else [segment_index]
        prompts, durations, seeds = [], [], []
        for index in indices:
            seconds = prompt_segments.seconds_for(index)
            prompts.append(prompt_segments.text_for(index))
            durations.append(fallback_seconds if seconds is None else seconds)
            seeds.append(seed_start + index - 1)
        return io.NodeOutput(prompts, durations, seeds)
