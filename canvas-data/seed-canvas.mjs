import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { randomUUID } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";

// root 从脚本自身位置推导：脚本在 <root>/canvas-data/ 下，root 是它的父目录。
// 这样 clone 到任何机器、任何目录都能跑，不再依赖写死的绝对路径。
const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const dataDirectory = path.join(root, "canvas-data");
const envPath = path.join(root, ".env");

if (!existsSync(envPath)) {
    console.error(`[seed-canvas] 找不到 ${envPath}`);
    console.error("[seed-canvas] 请先把 .env.example 复制为 .env：");
    console.error(`  cp "${path.join(root, ".env.example")}" "${envPath}"`);
    console.error("[seed-canvas] 或直接运行 python bootstrap.py 生成 .env 和 MUSE2API_KEY。");
    process.exit(1);
}

const env = readFileSync(envPath, "utf8");

function readEnvValue(name, fallback = "") {
    const line = env.split(/\r?\n/).find((raw) => {
        const trimmed = raw.trim();
        return !trimmed.startsWith("#") && trimmed.startsWith(`${name}=`);
    });
    if (!line) return fallback;
    const value = line.slice(line.indexOf("=") + 1).trim().replace(/^['"]|['"]$/g, "");
    return value || fallback;
}

const apiKey = readEnvValue("MUSE2API_KEY");
if (!apiKey) {
    console.error(`[seed-canvas] ${envPath} 里没有 MUSE2API_KEY（或它是空的）。`);
    console.error("[seed-canvas] 运行 python bootstrap.py 会自动生成一个，或在 .env 里手动填。");
    process.exit(1);
}

// 端口跟随 .env 的 MUSE2API_PORT，默认 18610；避免写死导致改端口后渠道仍指旧地址。
const rawPort = readEnvValue("MUSE2API_PORT", "18610");
const apiPort = Number.parseInt(rawPort, 10);
if (!Number.isInteger(apiPort) || apiPort <= 0 || apiPort > 65535) {
    console.error(`[seed-canvas] MUSE2API_PORT 不是合法端口：${rawPort}`);
    process.exit(1);
}
const baseUrl = `http://127.0.0.1:${apiPort}`;

const imageSource = String.raw`async function main(params) {
    const { model, prompt, images, options, apiKey, baseUrl, utils } = params;
    const settings = options || {};
    const absolute = (url) => /^(https?:|data:|blob:)/i.test(url)
        ? url
        : new URL(url, baseUrl).href;
    const normalize = (data) => {
        const items = Array.isArray(data)
            ? data
            : (data && (data.data || data.images || data.results)) || [];
        return items.map((item) => {
            if (typeof item === "string") return absolute(item);
            if (item && typeof item === "object" && typeof item.url === "string") {
                return { ...item, url: absolute(item.url) };
            }
            return item;
        });
    };
    const fields = {
        model,
        prompt,
        n: 1,
        response_format: "url",
    };
    if (settings.ratio && settings.ratio !== "auto") fields.aspect_ratio = settings.ratio;
    else if (settings.size) fields.size = settings.size;
    const headers = { Authorization: "Bearer " + apiKey };
    if (images && images.length) {
        const form = new FormData();
        for (const [name, value] of Object.entries(fields)) form.set(name, String(value));
        for (const image of images) form.append("image", await utils.toBlob(image), "ref.png");
        const data = await utils.request({
            method: "post",
            url: utils.http.url("/images/edits"),
            headers,
            data: form,
            timeout: 600000,
        });
        const items = normalize(data);
        if (!items.length) throw new Error("Muse image returned no data");
        return items;
    }
    const data = await utils.request({
        method: "post",
        url: utils.http.url("/images/generations"),
        headers: { ...headers, "Content-Type": "application/json" },
        data: fields,
        timeout: 600000,
    });
    const items = normalize(data);
    if (!items.length) throw new Error("Muse image returned no data");
    return items;
}`;

const videoSource = String.raw`async function main(params) {
    const { model, prompt, images, taskId, options, apiKey, baseUrl, utils } = params;
    const headers = { Authorization: "Bearer " + apiKey };
    const absolute = (url) => /^(https?:|data:|blob:)/i.test(url)
        ? url
        : new URL(url, baseUrl).href;
    if (taskId) {
        const state = await utils.request({
            method: "get",
            url: utils.http.url("/videos/" + encodeURIComponent(taskId)),
            headers,
            timeout: 60000,
        });
        if (state.status === "completed") {
            const rawUrl = state.url || (state.result && state.result.url) || (state.video && state.video.url);
            if (!rawUrl) throw new Error("Muse video completed without a URL");
            return { status: "completed", result: { url: absolute(rawUrl) } };
        }
        if (state.status === "failed" || state.status === "cancelled") {
            return { status: "failed", message: state.error || "Muse video failed" };
        }
        return { status: "pending" };
    }
    const body = { model, prompt };
    const settings = options || {};
    const seconds = Number(settings.seconds);
    if (Number.isFinite(seconds) && seconds > 0) body.duration = Math.round(seconds);
    if (settings.ratio && settings.ratio !== "auto") body.size = settings.ratio;
    else if (settings.size) body.size = settings.size;
    if (images && images.length) {
        body.images = [];
        for (const image of images) body.images.push({ url: await utils.toDataUrl(image) });
    }
    const created = await utils.request({
        method: "post",
        url: utils.http.url("/videos"),
        headers: { ...headers, "Content-Type": "application/json" },
        data: body,
        timeout: 60000,
    });
    const id = created.id || created.task_id;
    if (!id) throw new Error("Muse video did not return a task id");
    return { id };
}`;

const channel = {
    id: "muse-local",
    name: "Muse 本地",
    baseUrl,
    groups: [
        {
            id: "muse-local-default",
            name: "默认分组",
            apiKey,
            models: [
                { name: "muse-spark", capability: "text", scriptId: "openai-text" },
                { name: "muse-image", capability: "image", scriptId: "muse-image-v1" },
                { name: "muse-video", capability: "video", scriptId: "muse-video-v1" },
            ],
        },
    ],
};

const scripts = {
    state: {
        scripts: [
            {
                id: "muse-image-v1",
                name: "Muse 生图 / 改图",
                description: "POST /v1/images/generations；有参考图时 POST /v1/images/edits",
                logo: "/icons/openai.svg",
                invertInDark: true,
                capability: "image",
                source: imageSource,
            },
            {
                id: "muse-video-v1",
                name: "Muse 视频",
                description: "POST /v1/videos（JSON）；GET /v1/videos/{id} 轮询",
                logo: "/icons/openai.svg",
                invertInDark: true,
                capability: "video",
                source: videoSource,
            },
        ],
        removedBuiltinIds: [],
        pluginScripts: [],
    },
    version: 1,
};

function writeJson(relative, value) {
    const file = path.join(dataDirectory, relative);
    mkdirSync(path.dirname(file), { recursive: true });
    writeFileSync(file, JSON.stringify(value, null, 2), "utf8");
    console.log(`wrote ${file}`);
}

mkdirSync(dataDirectory, { recursive: true });
if (!existsSync(path.join(dataDirectory, "workspace.json"))) {
    writeJson("workspace.json", { schemaVersion: 1, id: randomUUID() });
}
writeJson("private/channels/channels.json", { key: "channels", value: [channel] });
writeJson("scripts/state.json", { key: "state", value: scripts });

console.log("seeded Muse channel: muse-local / muse-local-default");
console.log("models: muse-spark (text), muse-image (image), muse-video (video)");
console.log(`baseUrl: ${baseUrl}`);
