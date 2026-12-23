// node --test: lets a test load a source file whose relative imports have no extension (as Metro and tsc write them):
// "./deployment" resolves to "./deployment.ts". Tests only; the apps' bundler resolves these itself.
import { register } from "node:module";

register("./ts-resolve-hooks.mjs", import.meta.url);
