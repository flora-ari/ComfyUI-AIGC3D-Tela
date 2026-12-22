from comfy_api.latest import ComfyExtension

from .segments import TelaSegments
from .video import TelaVideo

WEB_DIRECTORY = "./web"


class TelaExtension(ComfyExtension):
    async def get_node_list(self):
        return [TelaSegments, TelaVideo]


async def comfy_entrypoint():
    return TelaExtension()
