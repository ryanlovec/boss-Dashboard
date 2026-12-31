// 仅处理一批文字。启动器把本文件和固定版本的 pi-ai 放在同一运行目录。
import {readFileSync} from "node:fs";

async function processBatch() {
    let sent = false;
    let status = 0;
    let usage;
    try {
        const {createModels} = await import("@earendil-works/pi-ai/models");
        const {deepseekProvider} = await import("@earendil-works/pi-ai/providers/deepseek");
        const models = createModels();
        models.setProvider(deepseekProvider());
        const model = models.getModel("deepseek", "deepseek-flash");
        if (!model) return {unavailable: true};

        const {key, payload} = JSON.parse(readFileSync(0, "utf8"));
        const [system, user] = payload.messages;
        const reply = await models.complete(model, {
            systemPrompt: system.content,
            messages: [{role: "user", content: user.content, timestamp: 0}],
        }, {
            apiKey: key, maxTokens: payload.max_tokens, maxRetries: 0, timeoutMs: 40000,
            onPayload(params) {
                params.thinking = payload.thinking;
                params.response_format = payload.response_format;
                params.stream_options = {include_usage: true};
            },
            async fetch(url, options) {
                if (sent || String(url) !== "https://api.deepseek.com/chat/completions") {
                    throw new Error("Unexpected request");
                }
                sent = true;
                const response = await fetch(url, {...options, redirect: "error"});
                status = response.status;
                return response;
            },
            onProviderStreamEvent(event) {
                if (event.usage) {
                    const {prompt_cache_hit_tokens, prompt_cache_miss_tokens} = event.usage;
                    usage = {prompt_cache_hit_tokens, prompt_cache_miss_tokens};
                }
            },
        });
        if (reply.stopReason === "stop") {
            const content = reply.content.filter(item => item.type === "text").map(item => item.text).join("");
            return {status, content, usage};
        }
    } catch {
        // 不回传 SDK 错误、请求头、字幕或服务端错误正文。
    }
    // 只有明确未发出请求，Python 才可以换直连通道。
    return sent ? {status, usage} : {unavailable: true};
}

process.stdout.write(JSON.stringify(await processBatch()));
