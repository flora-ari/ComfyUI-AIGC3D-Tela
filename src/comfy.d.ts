declare module "*/scripts/app.js" {
  export const app: {
    registerExtension(extension: {
      name: string;
      getNodeMenuItems: typeof import("./size.js").getNodeMenuItems;
    }): void;
  };
}
