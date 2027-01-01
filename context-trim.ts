// Modified for the ple-harness-cb entry (not part of the Google template).
/**
 * Keeps the model's context small: when it passes PT_TRIM_TOKENS, the output
 * of older tool calls is cut to its first lines, in one go. The KEEP most
 * recent tool results stay whole.
 *
 * Each cut changes the start of the context, so the prompt cache is lost and
 * the whole context is billed at the full input price (20 times the cached
 * price on Gemini). An earlier version cut every 5 results: in a dev run with
 * Gemini Helium, the cuts sent about a million tokens again at the full price. A cut is made only
 * when it is large enough to pay for itself.
 *
 * The cut point is computed from the messages alone, so a resumed session gets
 * the same one.
 *
 * PT_TRIM_KEEP (default 10; 0 turns this off), PT_TRIM_TOKENS (default 200000,
 * at most half of the model's context window), PT_TRIM_CHARS (default 400).
 */
import type {ExtensionAPI} from '@earendil-works/pi-coding-agent';

const KEEP = Number(process.env.PT_TRIM_KEEP ?? "10");
const TOKENS = Math.max(1000, Number(process.env.PT_TRIM_TOKENS ?? "200000"));
// a cut must remove at least this share of the limit
const MIN_SHARE = 0.25;
const IMAGE_TOKENS = 1500;
const TOKEN_CHARS = 3; // numbers and paths take more tokens than prose
// A request over 20 MB is refused (Google AI Studio, error 413), and so is each
// one after it. Past IMAGE_MAX characters of images, the oldest ones go until
// IMAGE_LOW remain. The newest image always stays.
const IMAGE_MAX = Number(process.env.PT_IMAGE_MAX ?? "15000000");
const IMAGE_LOW = IMAGE_MAX / 2;
const CHARS = Math.max(100, Number(process.env.PT_TRIM_CHARS ?? "400"));

type Part = {type: string; text?: string; [k: string]: unknown};
type Msg = {role?: string; content?: unknown; [k: string]: unknown};

/** The text of a tool result cut to CHARS, with a note; images are dropped. */
export function shorten(content: Part[]): Part[] | null {
	const text = content.filter((p) => p.type === "text").map((p) => p.text ?? "").join("\n");
	const images = content.some((p) => p.type !== "text");
	if (text.length <= CHARS + 200 && !images) return null;
	const head = text.slice(0, CHARS);
	return [{
		type: "text",
		text: `${head}\n[harness: older output shortened from ${text.length} characters` +
			`${images ? " (image removed)" : ""}. Run the command or read the file again if you need it.]`,
	}];
}

/** A rough token count: 4 characters each, a fixed number for an image. */
export function tokens(content: unknown): number {
	if (!Array.isArray(content)) return String(content ?? "").length / TOKEN_CHARS;
	return (content as Part[]).reduce((n, p) =>
		n + (p.type === "image" ? IMAGE_TOKENS : JSON.stringify(p).length / TOKEN_CHARS), 0);
}

/** The indexes of the tool results to cut, for this limit. */
export function toCut(messages: Msg[], limit: number): Set<number> {
	const results: {i: number; gain: number}[] = [];
	let total = 0;
	let done = 0;
	messages.forEach((m, i) => {
		const size = tokens(m.content);
		total += size;
		if (m.role !== "toolResult") return;
		const short = Array.isArray(m.content) ? shorten(m.content as Part[]) : null;
		results.push({i, gain: short ? size - tokens(short) : 0});
		if (total <= limit || results.length - KEEP <= done) return;
		const gain = results.slice(done, results.length - KEEP).reduce((n, r) => n + r.gain, 0);
		if (gain < limit * MIN_SHARE) return;
		done = results.length - KEEP;
		total -= gain;
	});
	return new Set(results.slice(0, done).map((r) => r.i));
}

/** The messages whose images go: [message, part], from the messages alone. */
export function oldImages(messages: Msg[]): Set<string> {
	const gone = new Set<string>();
	const held: {key: string; size: number}[] = [];
	let sum = 0;
	messages.forEach((m, i) => {
		if (!Array.isArray(m.content)) return;
		(m.content as Part[]).forEach((p, k) => {
			if (p.type !== "image") return;
			const size = JSON.stringify(p).length;
			held.push({key: `${i}:${k}`, size});
			sum += size;
			if (sum <= IMAGE_MAX) return;
			while (held.length > 1 && sum > IMAGE_LOW) {
				const first = held.shift()!;
				sum -= first.size;
				gone.add(first.key);
			}
		});
	});
	return gone;
}

/** The messages without the images that oldImages() gives. */
export function dropImages(messages: Msg[]): Msg[] | null {
	const gone = oldImages(messages);
	if (gone.size === 0) return null;
	return messages.map((m, i) => !Array.isArray(m.content) ? m : {...m,
		content: (m.content as Part[]).map((p, k) => gone.has(`${i}:${k}`)
			? {type: "text", text: "[harness: older image removed. Read the file again if you need it.]"} : p)});
}

/** The messages with older tool results cut; the input is not changed. */
export function trim(messages: Msg[], limit = TOKENS): Msg[] | null {
	if (!(KEEP > 0)) return null;
	const cut = toCut(messages, limit);
	if (cut.size === 0) return null;
	let changed = false;
	const out = messages.map((m, i) => {
		if (!cut.has(i) || !Array.isArray(m.content)) return m;
		const short = shorten(m.content as Part[]);
		if (!short) return m;
		changed = true;
		return {...m, content: short};
	});
	return changed ? out : null;
}

export default function registerContextTrim(pi: ExtensionAPI) {
	pi.on("context", (event, ctx) => {
		try {
			const all = event.messages as unknown as Msg[];
			const light = dropImages(all);
			const messages = trim(light ?? all,
				Math.min(TOKENS, (ctx?.model?.contextWindow || 128000) / 2)) ?? light;
			return messages ? {messages: messages as unknown as typeof event.messages} : undefined;
		} catch {
			return undefined; // a fault here never stops the run
		}
	});
}
