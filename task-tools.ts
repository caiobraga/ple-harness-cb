// Copyright 2026 Google LLC
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

/**
 * Routes pi's read, write, edit, and bash tools to the task container through
 * the taskbridge Relay (TASK_RELAY_URL). The tools resolve relative paths and
 * run commands in the task's working directory (TASK_WORKDIR).
 */
import {
  type ExtensionAPI,
  createBashToolDefinition,
  createEditToolDefinition,
  createReadToolDefinition,
  createWriteToolDefinition,
} from '@earendil-works/pi-coding-agent';
import Type from "typebox";
import {readFile} from 'node:fs/promises';
import http from 'node:http';
import {tmpdir} from 'node:os';
import path from 'node:path';

const RELAY = process.env.TASK_RELAY_URL ?? "";
const WORKDIR = process.env.TASK_WORKDIR ?? "/";
const MAX_EXEC_SEC = 600;
const IMAGES: Record<string, string> = {
	".png": "image/png",
	".jpg": "image/jpeg",
	".jpeg": "image/jpeg",
	".gif": "image/gif",
	".webp": "image/webp",
};

interface RelayResponse {
	ok?: boolean;
	error?: string;
	truncated?: boolean;
	size?: number;
	content_b64?: string;
	output?: string;
	timed_out?: boolean;
	exit_code: number;
}

function relay(route: string, body: object): Promise<RelayResponse> {
	const url = new URL(`${RELAY}/${route}`);
	const data = Buffer.from(JSON.stringify(body));
	return new Promise((resolve, reject) => {
		const req = http.request(
			{
				hostname: url.hostname,
				port: url.port,
				path: url.pathname,
				method: "POST",
				headers: { "Content-Type": "application/json", "Content-Length": data.length },
			},
			(res) => {
				const chunks: Buffer[] = [];
				res.on("data", (chunk) => chunks.push(chunk));
				res.on("end", () => {
					try {
						const out = JSON.parse(Buffer.concat(chunks).toString() || "{}") as RelayResponse;
						if (res.statusCode !== 200) reject(new Error(out.error ?? `relay answered ${res.statusCode}`));
						else if (out.ok === false) reject(new Error(out.error));
						else resolve(out);
					} catch (err) {
						reject(err);
					}
				});
			},
		);
		req.on("error", reject);
		req.end(data);
	});
}

function quote(s: string): string {
	return `'${s.replace(/'/g, `'\\''`)}'`;
}

/**
 * Wraps `tool` so relative paths (e.g., "../data.csv") resolve and commands
 * start in `workdir`.
 *
 * `pi` uses the cwd of the context passed to a tool (which defaults to pi's own
 * scratch directory), so the tool receives a derived context whose `cwd` is
 * `workdir`. `Object.create` preserves the context's other properties, which pi
 * reads lazily.
 */
// tslint:disable-next-line:no-any
export function inTask(tool: any, workdir: string): any {
	return {
		...tool,
		// tslint:disable-next-line:no-any
		execute: (id: string, params: unknown, signal: unknown, onUpdate: unknown, ctx: any) =>
			tool.execute(id, params, signal, onUpdate, ctx && Object.create(ctx, { cwd: { value: workdir } })),
	};
}

/**
 * Returns a bash call's time limit in seconds: pi's `timeout` when it is a
 * positive number (or numeric string), capped at `max`. Zero, a negative
 * number, or an omitted value returns `max`, since 0 represents "no limit" in
 * pi.
 */
export function execLimit(timeout: unknown, max: number): number {
	const seconds = typeof timeout === "string" && timeout.trim() !== "" ? Number(timeout) : timeout;
	const usable = typeof seconds === "number" && Number.isFinite(seconds) && seconds > 0;
	return usable ? Math.max(1, Math.ceil(Math.min(seconds, max))) : max;
}

/**
 * Formats `exec` output as shown by a bash call, appending a truncation notice
 * at the end when the evaluator cut the middle of the output.
 */
export function execOutput(output: string, truncated: boolean): string {
	const note = "\n[the output was over 100 KB, so its middle was cut; write it to a file and read that in parts]\n";
	return truncated ? output + note : output;
}

/**
 * Returns true if `p` is pi's own temporary log file holding a long command's
 * output (`<tmp>/pi-bash-<16 hex>.log`), which stays local to the harness.
 */
export function isLocalTemp(p: string, tmp: string): boolean {
	return path.dirname(p) === tmp && /^pi-[a-z]+-[0-9a-f]{16}\.log$/.test(path.basename(p));
}

/** One MCP session per server, over the relay. */
class App {
	private headers: Record<string, string> = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"};
	private id = 0;
	private ready?: Promise<unknown>;
	// tslint:disable-next-line:no-any
	private list?: Promise<any[]>;
	constructor(readonly name: string, private readonly url: string) {}

	// tslint:disable-next-line:no-any
	private async send(method: string, params: object, note = false): Promise<any> {
		const id = ++this.id;
		const res = await fetch(this.url, {method: "POST", headers: this.headers, signal: AbortSignal.timeout(300_000),
			body: JSON.stringify({jsonrpc: "2.0", ...(note ? {} : {id}), method, params})});
		const sid = res.headers.get("mcp-session-id");
		if (sid) this.headers["Mcp-Session-Id"] = sid;
		const text = await res.text();
		if (note) return undefined;
		const data = text.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5));
		for (const chunk of data.length ? data : [text]) {
			let msg;
			try { msg = JSON.parse(chunk); } catch { continue; }
			for (const m of Array.isArray(msg) ? msg : [msg]) {
				if (m?.id !== id) continue;
				if (m.error) throw new Error(m.error.message ?? JSON.stringify(m.error));
				return m.result;
			}
		}
		throw new Error(`the app server answered ${res.status}: ${text.slice(0, 300)}`);
	}

	private start(): Promise<unknown> {
		this.ready ??= this.send("initialize", {protocolVersion: "2025-06-18", capabilities: {}, clientInfo: {name: "pi", version: "1"}})
			.then(() => this.send("notifications/initialized", {}, true))
			.catch((err) => { this.ready = undefined; throw err; });
		return this.ready;
	}

	// tslint:disable-next-line:no-any
	tools(): Promise<any[]> {
		this.list ??= (async () => {
			await this.start();
			const all = [];
			let cursor: string | undefined;
			for (let page = 0; page < 20; page++) {
				const r = await this.send("tools/list", cursor ? {cursor} : {});
				all.push(...(r?.tools ?? []));
				cursor = r?.nextCursor;
				if (!cursor) break;
			}
			return all;
		})().catch((err) => { this.list = undefined; throw err; });
		return this.list;
	}

	// tslint:disable-next-line:no-any
	async call(name: string, args: object): Promise<any> {
		await this.start();
		return this.send("tools/call", {name, arguments: args});
	}
}

const APP_CHARS = 50_000;

/**
 * Two fixed tools for the apps of the task: app_tools shows how to call some
 * of them, app_call calls one. Pi's tool_search adds each tool it finds to the
 * request. The tool list comes first in the request, so each search made the
 * model endpoint read the whole conversation again at the full price (in a
 * dev run, half of the cost of the task). PT_APPS holds {server: relay URL}.
 */
function registerApps(pi: ExtensionAPI) {
	const apps = Object.entries(JSON.parse(process.env.PT_APPS || "{}") as Record<string, string>)
		.map(([name, url]) => new App(name, url));
	if (!apps.length) return;
	const all = async () => (await Promise.all(apps.map(async (app) =>
		(await app.tools()).map((tool) => ({app, tool, full: `mcp__${app.name}__${tool.name}`}))))).flat();
	const text = (s: string) => ({content: [{type: "text" as const, text: s.length <= APP_CHARS ? s
		: `${s.slice(0, APP_CHARS)}\n[harness: cut from ${s.length} characters. Ask for fewer items or use a filter.]`}], details: {}});

	pi.registerTool({
		name: "app_tools",
		label: "App tools",
		description: "Shows the description and the arguments of app tools. Give their names, or words to search for. Ask for all the tools you need in one call.",
		parameters: Type.Object({query: Type.String({description: "tool names or words, separated by spaces"})}),
		execute: async (_id: string, {query}: {query: string}) => {
			const words = query.toLowerCase().split(/[\s,;]+/).filter(Boolean);
			const rows = (await all()).map((t) => {
				const name = t.full.toLowerCase(), about = String(t.tool.description ?? "").toLowerCase();
				const score = words.reduce((n, w) => n + (name === w || t.tool.name.toLowerCase() === w ? 100
					: name.includes(w) ? 3 : about.includes(w) ? 1 : 0), 0);
				return {...t, score};
			}).filter((t) => t.score > 0).sort((a, b) => b.score - a.score);
			const exact = rows.filter((t) => t.score >= 100);
			const show = (exact.length ? exact : rows).slice(0, 15);
			if (!show.length) return text("No app tool matches. The task message lists the tools.");
			return text(show.map((t) => `${t.full}\n${String(t.tool.description ?? "").slice(0, 1200)}\narguments: ${JSON.stringify(t.tool.inputSchema ?? {})}`).join("\n\n"));
		},
	} as never);

	pi.registerTool({
		name: "app_call",
		label: "App call",
		description: "Calls one app tool of the task, for example to read, create, update or send. See its arguments with app_tools first.",
		parameters: Type.Object({
			tool: Type.String({description: "the tool's name, as app_tools or the task message gives it"}),
			arguments_json: Type.String({description: "the arguments as one JSON object, for example {\"limit\": 20}"}),
		}),
		execute: async (_id: string, input: {tool: string; arguments_json: string}) => {
			const found = (await all()).find((t) => t.full === input.tool) ?? (await all()).find((t) => t.tool.name === input.tool);
			if (!found) throw new Error(`there is no app tool ${input.tool}; find it with app_tools`);
			let args;
			try { args = JSON.parse(input.arguments_json || "{}"); } catch (err) { throw new Error(`arguments_json is not valid JSON: ${err}`); }
			if (!args || typeof args !== "object" || Array.isArray(args)) throw new Error("arguments_json must be one JSON object");
			const r = await found.app.call(found.tool.name, args);
			// tslint:disable-next-line:no-any
			const parts = (r?.content ?? []) as any[];
			const out = parts.map((p) => p.type === "text" ? p.text : p.type === "image" ? "" : JSON.stringify(p)).filter(Boolean).join("\n")
				|| (r?.structuredContent ? JSON.stringify(r.structuredContent) : "(no text in the answer)");
			if (r?.isError) throw new Error(`${out.slice(0, 4000)}\narguments of ${found.full}: ${JSON.stringify(found.tool.inputSchema ?? {}).slice(0, 4000)}`);
			const images = parts.filter((p) => p.type === "image").map((p) => ({type: "image" as const, data: p.data, mimeType: p.mimeType}));
			const done = text(out);
			return {...done, content: [...done.content, ...images]};
		},
	} as never);
}

/**
 * Registers taskbridge-backed read, write, edit, and bash tools on the pi
 * coding agent extension API.
 */
// tslint:disable-next-line:no-default-export
export default function registerTaskTools(pi: ExtensionAPI) {
	// pi saves a long command's output to a local temp file and points the model at it; reads of that file stay local.
	const isLocal = (p: string) => isLocalTemp(p, tmpdir());

	const readOp = async (p: string) => {
		if (isLocal(p)) return readFile(p);
		const r = await relay("read_file", { path: p });
		if (r.truncated) throw new Error(`${p} is ${r.size} bytes, over the 10 MB a read returns; use bash on it`);
		return Buffer.from(r.content_b64 ?? "", "base64");
	};
	const writeOp = async (p: string, content: string) => {
		await relay("write_file", { path: p, content_b64: Buffer.from(content).toString("base64") });
	};
	// No separate access check: readOp and writeOp report a missing or unwritable file, one round trip fewer.
	const access = async () => {};
	// tslint:disable-next-line:no-any
	const register = (tool: any) => pi.registerTool(inTask(tool, WORKDIR));

	register(
		createReadToolDefinition(WORKDIR, {
			operations: {
			readFile: readOp,
				access,
				detectImageMimeType: async (p) => IMAGES[path.extname(p).toLowerCase()] ?? null,
			},
		}),
	);
	// The relay's write_file creates missing parent directories.
	register(createWriteToolDefinition(WORKDIR, { operations: { writeFile: writeOp, mkdir: async () => {} } }));
	register(createEditToolDefinition(WORKDIR, { operations: { readFile: readOp, writeFile: writeOp, access } }));
	register(
		createBashToolDefinition(WORKDIR, {
			operations: {
				exec: async (command, cwd, { onData, signal, timeout }) => {
					if (signal?.aborted) throw new Error("aborted");
					const limit = execLimit(timeout, MAX_EXEC_SEC);
					const run = relay("exec", { command: `cd ${quote(cwd)} || exit 1\n${command}`, timeout_sec: limit });
					// The relay cannot cancel an exec: an abort stops the wait, and the command runs on to its time limit.
					const abort = new Promise<never>((_, reject) =>
						signal?.addEventListener("abort", () => reject(new Error("aborted")), { once: true }),
					);
					const r = await Promise.race([run, abort]);
					const output = execOutput(r.output ?? "", Boolean(r.truncated));
					if (output) onData(Buffer.from(output));
					if (r.timed_out) throw new Error(`timeout:${limit}`);
					return { exitCode: r.exit_code };
				},
			},
		}),
	);

	registerApps(pi);

	pi.on("before_agent_start", (event) => {
		event.systemPromptOptions.cwd = WORKDIR;
	});
}
