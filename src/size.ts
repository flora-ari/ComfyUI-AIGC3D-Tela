interface SizeWidget {
  name: string;
  value: number;
  disabled?: boolean;
  callback?(value: number): void;
}

interface SizeNode {
  comfyClass?: string;
  type?: string;
  inputs?: { name: string; widget?: { name: string }; link?: number | string | null }[];
  widgets?: SizeWidget[];
  graph?: { beforeChange(): void; afterChange(): void };
  onWidgetChanged?(name: string, value: number, oldValue: number, widget: SizeWidget): void;
  setDirtyCanvas(foreground: boolean, background: boolean): void;
}

function editableSize(node: SizeNode) {
  const width = node.widgets?.find((widget) => widget.name === "width");
  const height = node.widgets?.find((widget) => widget.name === "height");
  if (!width || !height || width.disabled || height.disabled) return;
  if (node.inputs?.some((input) => input.link != null &&
    ["width", "height"].includes(input.widget?.name ?? input.name))) return;
  return { width, height };
}

function changeSize(node: SizeNode, size?: readonly [number, number]) {
  const widgets = editableSize(node);
  if (!widgets) return;
  const { width, height } = widgets;
  const previous = [width.value, height.value];
  const [nextWidth, nextHeight] = size ?? [height.value, width.value];
  node.graph?.beforeChange();
  width.value = nextWidth;
  height.value = nextHeight;
  for (const [index, widget] of [width, height].entries()) {
    widget.callback?.(widget.value);
    node.onWidgetChanged?.(widget.name, widget.value, previous[index], widget);
  }
  node.graph?.afterChange();
  node.setDirtyCanvas(true, true);
}

export function getNodeMenuItems(node: SizeNode) {
  if ((node.comfyClass ?? node.type) !== "AIGC3D_TelaVideo") return [];
  const disabled = !editableSize(node);
  const presets = [
    ["横屏 960 × 544", 960, 544],
    ["竖屏 544 × 960", 544, 960],
    ["横屏 1280 × 736", 1280, 736],
    ["竖屏 736 × 1280", 736, 1280],
  ] as const;
  return [{
    content: "Tela · 视频尺寸",
    disabled,
    submenu: {
      options: [
        { content: "交换宽高", disabled, callback: () => changeSize(node) },
        ...presets.map(([content, width, height]) => ({
          content, disabled, callback: () => changeSize(node, [width, height]),
        })),
      ],
    },
  }];
}
