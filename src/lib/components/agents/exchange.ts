import { v4 as uuid } from 'uuid';
import { hanoiId } from './hanoi';
import { operators } from './expression';
import {
	ordered,
	localSkill,
	localModel,
	type Workflow,
	type Step,
	type Kind,
	type Block
} from './workflow';

export const methods = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'];

export function redact<T>(data: T): T {
	return JSON.parse(
		JSON.stringify(data, (key, value) => {
			if (
				/^(authorization|cookie|set-cookie|x-api-key|api[_-]?key|password|secret|access_token|refresh_token|token)$/i.test(
					key
				)
			)
				return '[ẩn]';
			// Any header may carry a key, whatever its name.
			if (key === 'headers' && value && typeof value === 'object')
				return Object.fromEntries(
					Object.entries(value).map(([k, v]) => [
						k,
						/^(accept|content-type)$/i.test(k) ? v : '[ẩn]'
					])
				);
			if (typeof value === 'string')
				return value
					.replace(/Bearer\s+[\w.+~/-]+=*/gi, 'Bearer [ẩn]')
					.replace(/\bsk-[\w-]{16,}/g, '[ẩn]')
					.replace(/([?&](?:token|key|api_key)=)[^&\s]+/gi, '$1[ẩn]');
			return value;
		})
	);
}
export function downloadJSON(name: string, value: unknown) {
	const url = URL.createObjectURL(
		new Blob([JSON.stringify(redact(value), null, 2)], { type: 'application/json' })
	);
	const a = document.createElement('a');
	a.href = url;
	a.download = name;
	a.click();
	setTimeout(() => URL.revokeObjectURL(url), 30000);
}
export function templateOf(flow: Workflow) {
	return flow.template ?? ([hanoiId, 'demo-revenue'].includes(flow.id) ? flow.id : 'custom');
}
export function serialize(flow: Workflow) {
	ordered(flow);
	return {
		format: 'agent-workspace',
		version: 1,
		name: flow.name,
		template: templateOf(flow),
		// Pinned output is test data and may be private. A credential is only its owner's.
		nodes: flow.nodes.map(({ id, position, data }) => ({
			id,
			position,
			data: { ...data, pin: undefined, credential: undefined, instruction: undefined }
		})),
		edges: flow.edges.map(({ source, target, sourceHandle }) => ({ source, target, sourceHandle }))
	};
}
function invalid(): never {
	throw Error('Workflow JSON không hợp lệ. Chọn tệp Agent Workspace phiên bản 1.');
}
type Check = (value: unknown) => boolean;
const text: Check = (v) => typeof v === 'string';
const flag: Check = (v) => typeof v === 'boolean';
const count: Check = (v) => Number.isFinite(v) && (v as number) >= 0;
const one =
	(...allowed: string[]): Check =>
	(v) =>
		allowed.includes(v as string);
const record =
	(shape: Record<string, Check>): Check =>
	(v) =>
		!!v &&
		typeof v === 'object' &&
		Object.entries(shape).every(([key, check]) => check((v as Record<string, unknown>)[key]));
const list =
	(check: Check): Check =>
	(v) =>
		Array.isArray(v) && v.length <= 100 && v.every(check);
const texts: Check = (v) =>
	!!v && typeof v === 'object' && !Array.isArray(v) && Object.values(v).every(text);
const operator = one(...Object.keys(operators));
const checks: Partial<Record<keyof Step, Check>> = {
	schedule: text,
	message: text,
	webhook: record({ method: one(...methods), respond: one('now', 'end') }),
	mcp: record({
		description: text,
		message: (v) => v === undefined || text(v),
		fields: (v) =>
			v === undefined || list(record({ name: text, type: one('text', 'number', 'flag') }))(v)
	}),
	source: one('weather', 'air'),
	skill: text,
	model: text,
	prompt: text,
	json: flag,
	method: one(...methods),
	url: text,
	headers: texts,
	arguments: texts,
	body: text,
	code: text,
	conditions: list(record({ left: text, op: operator, right: text })),
	combine: one('and', 'or'),
	left: text,
	rules: list(record({ op: operator, right: text })),
	fields: list(record({ name: text, value: text })),
	keep: flag,
	value: text,
	operation: one('split', 'aggregate', 'sort', 'limit', 'unique'),
	field: text,
	descending: flag,
	count,
	last: flag,
	mode: one('append', 'position', 'key'),
	size: count,
	seconds: text,
	workflow: text,
	query: text,
	hours: text,
	together: flag,
	to: text,
	subject: text,
	word: flag,
	width: count,
	height: count,
	disabled: flag,
	onError: one('continue', 'branch'),
	retries: count,
	retryWait: count
};
/** The settings a step of each kind keeps. Tools and credentials are left out: a file must not pick them. */
const settings: Record<Kind, (keyof Step)[]> = {
	input: ['schedule', 'message', 'webhook', 'mcp'],
	tool: ['source'],
	skill: ['skill'],
	ai: ['model', 'prompt', 'json'],
	http: ['method', 'url', 'headers', 'body'],
	code: ['code'],
	if: ['conditions', 'combine'],
	switch: ['left', 'rules'],
	filter: ['conditions', 'combine'],
	set: ['fields', 'keep', 'value'],
	list: ['operation', 'field', 'descending', 'count', 'last'],
	merge: ['mode', 'field'],
	loop: ['size'],
	wait: ['seconds'],
	subflow: ['workflow'],
	mail: ['query', 'hours', 'count', 'together'],
	sendmail: ['to', 'subject', 'value', 'word'],
	mcp: ['arguments'],
	stop: ['value'],
	output: ['value'],
	note: ['value', 'width', 'height']
};
/** A step saved before conditions and error handling took their present form. */
export function upgrade(step: Step & { continueOnError?: boolean }): Step {
	const { continueOnError, ...rest } = step;
	if (continueOnError) rest.onError = 'continue';
	if (rest.kind === 'if' && !rest.conditions) {
		const old = rest as Step & { op?: 'contains'; right?: string };
		rest.conditions = [{ left: old.left ?? '', op: old.op ?? 'contains', right: old.right ?? '' }];
		delete old.left;
		delete old.op;
		delete old.right;
	}
	return rest;
}
export function parseWorkflow(text: string, block: (step: Step, x: number) => Block): Workflow {
	if (new Blob([text]).size > 1048576) throw Error('Giới hạn tệp là 1 MB.');
	const raw = JSON.parse(text);
	if (
		!raw ||
		raw.format !== 'agent-workspace' ||
		raw.version !== 1 ||
		!['custom', 'demo-revenue', hanoiId].includes(raw.template) ||
		typeof raw.name !== 'string' ||
		!raw.name.trim() ||
		raw.name.length > 200 ||
		!Array.isArray(raw.nodes) ||
		raw.nodes.length > 200 ||
		!Array.isArray(raw.edges) ||
		raw.edges.length > 500 ||
		// The built-in templates are a single line.
		(raw.template !== 'custom' && raw.edges.length !== raw.nodes.length - 1)
	)
		invalid();
	const ids = new Map<string, string>();
	const nodes: Block[] = raw.nodes.map((n: typeof raw) => {
		const d = n?.data;
		if (
			typeof n?.id !== 'string' ||
			!n.id ||
			ids.has(n.id) ||
			!d ||
			!Object.hasOwn(settings, d.kind) ||
			typeof d.label !== 'string' ||
			!d.label.trim() ||
			d.label.length > 200 ||
			![n.position?.x, n.position?.y].every((v) => Number.isFinite(v) && Math.abs(v) < 1e6)
		)
			invalid();
		const saved = upgrade({ ...d });
		const step: Record<string, unknown> = { label: d.label, kind: d.kind };
		const common = ['input', 'output', 'note'].includes(d.kind)
			? []
			: ['disabled', 'onError', 'retries', 'retryWait'];
		for (const key of [...settings[d.kind as Kind], ...common] as (keyof Step)[]) {
			if (saved[key] === undefined) continue;
			if (!checks[key]!(saved[key])) invalid();
			step[key] = saved[key];
		}
		if (d.kind === 'skill' && !d.skill) invalid();
		const node = block(step as unknown as Step, n.position.x);
		node.position.y = n.position.y;
		ids.set(n.id, node.id);
		return node;
	});
	const edges = raw.edges.map((e: typeof raw) => ({
		id: uuid(),
		source: ids.get(e?.source) ?? invalid(),
		target: ids.get(e?.target) ?? invalid(),
		...(/^(true|false|done|loop|else|error|r\d{1,2})$/.test(e.sourceHandle) && {
			sourceHandle: e.sourceHandle
		})
	}));
	const flow: Workflow = {
		id: uuid(),
		name: raw.name.trim(),
		template: raw.template,
		nodes,
		edges
	};
	const path = ordered(flow).map((n) => n.data);
	const kinds = path.map((s) => s.kind).join('/');
	if (raw.template === hanoiId) {
		if (
			!/^input\/tool\/tool\/skill(?:\/skill)*\/ai\/output$/.test(kinds) ||
			path
				.slice(4, -2)
				.some(
					(s, i) =>
						s.skill === localSkill ||
						s.skill === 'hanoi-week' ||
						(s.skill === 'hanoi-trends' && i !== 0)
				) ||
			path[1].source !== 'weather' ||
			path[2].source !== 'air' ||
			path[3].skill !== 'hanoi-week'
		)
			invalid();
	} else if (raw.template === 'demo-revenue') {
		if (kinds !== 'input/tool/skill/ai/output' || path[1].source || path[2].skill !== localSkill)
			invalid();
	} else if (
		path.some((s) => s.kind === 'tool' || s.skill === localSkill || s.skill === 'hanoi-week')
	)
		invalid();
	if (raw.template !== 'demo-revenue' && path.some((s) => s.model === localModel)) invalid();
	return flow;
}
