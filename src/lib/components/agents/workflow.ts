import { isCVSkill, cvInstruction, samplePrefix } from './resume';
import { trends } from './trends';
import { evaluate, sourceUrl, summarize, hanoiId, type Series } from './hanoi';
import { operators, type Operator } from './expression';
import type { Node, Edge } from '@xyflow/svelte';
export type Kind =
	| 'input'
	| 'tool'
	| 'skill'
	| 'ai'
	| 'http'
	| 'code'
	| 'if'
	| 'switch'
	| 'filter'
	| 'set'
	| 'list'
	| 'merge'
	| 'loop'
	| 'wait'
	| 'subflow'
	| 'mail'
	| 'sendmail'
	| 'mcp'
	| 'stop'
	| 'output'
	| 'note';
export type Condition = { left: string; op: Operator; right: string };
/** What a step does. `backend/open_webui/utils/workflow_engine.py` reads the same fields. */
export type Step = {
	kind: Kind;
	label: string;
	/** input: a recurrence rule, the text a scheduled run starts with, and the webhook. */
	schedule?: string;
	message?: string;
	webhook?: { method: string; respond: 'now' | 'end' };
	/** input: what an AI app sees of the workflow. Without fields it sends one text, which `message` explains. */
	mcp?: {
		description: string;
		message?: string;
		fields?: {
			name: string;
			type: 'text' | 'number' | 'flag';
			note?: string;
			optional?: boolean;
		}[];
	};
	/** tool: only in the built-in templates, which run in the browser. */
	source?: 'weather' | 'air';
	skill?: string;
	/** ai */
	model?: string;
	prompt?: string;
	instruction?: string;
	tools?: string[];
	json?: boolean;
	/** http */
	method?: string;
	url?: string;
	headers?: Record<string, string>;
	body?: string;
	credential?: string;
	code?: string;
	/** if, filter */
	conditions?: Condition[];
	combine?: 'and' | 'or';
	/** switch */
	left?: string;
	rules?: Omit<Condition, 'left'>[];
	/** set: fields, or `value` as one text or JSON. output: `value`. stop: the message. note: the text. */
	fields?: { name: string; value: string }[];
	keep?: boolean;
	value?: string;
	/** list */
	operation?: 'split' | 'aggregate' | 'sort' | 'limit' | 'unique';
	/** list, merge: the field it works on. */
	field?: string;
	descending?: boolean;
	count?: number;
	last?: boolean;
	mode?: 'append' | 'position' | 'key';
	/** loop: items per round. */
	size?: number;
	seconds?: string;
	/** subflow: the id of another saved workflow. */
	workflow?: string;
	/** mail: a Gmail search, how far back it looks, and whether all messages make one item. `count` is the most it reads. */
	query?: string;
	hours?: string;
	together?: boolean;
	/** sendmail: `value` is the text, in Markdown. Without `to` it goes to the mailbox itself. `word` attaches it as .docx. */
	to?: string;
	subject?: string;
	word?: boolean;
	/** mcp: a tool of an MCP server, and what each of its inputs gets. */
	server?: string;
	tool?: string;
	arguments?: Record<string, string>;
	/** note */
	width?: number;
	height?: number;
	/** Skip this step and pass its input on. */
	disabled?: boolean;
	/** After a failure, pass {"error", "input"} on, or send it through a port of its own. Otherwise the run stops. */
	onError?: 'continue' | 'branch';
	retries?: number;
	retryWait?: number;
	/** In runs from the editor, use these items instead of running the step. */
	pin?: unknown;
};
export type Block = Node<Step>;
export type Workflow = {
	template?: string;
	id: string;
	name: string;
	nodes: Block[];
	edges: Edge[];
	settings?: { errorWorkflow?: string };
};
export type Port = { id?: string; label: string };
/** The outputs of a step. Its work continues from the first one. */
export function portsOf(step: Step): Port[] {
	if (['output', 'stop', 'note'].includes(step.kind)) return [];
	const ports: Port[] =
		step.kind === 'if'
			? [
					{ id: 'true', label: 'Đúng' },
					{ id: 'false', label: 'Sai' }
				]
			: step.kind === 'loop'
				? [
						{ id: 'done', label: 'Xong' },
						{ id: 'loop', label: 'Lặp' }
					]
				: step.kind === 'switch'
					? [
							...(step.rules ?? []).map((rule, i) => ({
								id: 'r' + i,
								label: rule.right || operators[rule.op]
							})),
							{ id: 'else', label: 'Còn lại' }
						]
					: [{ label: '' }];
	return step.onError === 'branch' ? [...ports, { id: 'error', label: 'Lỗi' }] : ports;
}
/** Ids reachable from `start`, following the edges forwards or backwards. Includes `start`. */
export function reach(edges: Edge[], start: string, backwards = false) {
	const seen = new Set([start]);
	for (const id of seen)
		for (const e of edges)
			if ((backwards ? e.target : e.source) === id) seen.add(backwards ? e.source : e.target);
	return seen;
}
/** The edges without those that lead from a loop's body back to the loop. */
export function forward({ nodes, edges }: Pick<Workflow, 'nodes' | 'edges'>) {
	const bodies = new Map(
		nodes
			.filter((n) => n.data.kind === 'loop')
			.map(({ id }) => {
				const body = new Set(
					edges.flatMap((e) =>
						e.source === id && e.sourceHandle === 'loop' && e.target !== id ? [e.target] : []
					)
				);
				for (const step of body)
					for (const e of edges) if (e.source === step && e.target !== id) body.add(e.target);
				return [id, body];
			})
	);
	return edges.filter(
		(e) =>
			!(
				bodies.has(e.target) &&
				((e.source === e.target && e.sourceHandle === 'loop') ||
					bodies.get(e.target)!.has(e.source))
			)
	);
}
/** The steps the trigger leads to, each after all of its sources. Throws when the graph cannot run. */
export function ordered(flow: Workflow) {
	const nodes = flow.nodes.filter((n) => n.data.kind !== 'note');
	const byId = new Map(nodes.map((n) => [n.id, n]));
	if (byId.size !== nodes.length) throw Error('Trùng mã bước.');
	const [input, ...inputs] = nodes.filter((n) => n.data.kind === 'input');
	const outputs = nodes.filter((n) => n.data.kind === 'output');
	if (!input || inputs.length || outputs.length !== 1)
		throw Error('Cần đúng một bước kích hoạt và một bước kết quả.');
	for (const e of flow.edges) {
		if (!byId.has(e.source) || !byId.has(e.target))
			throw Error('Đường nối trỏ tới bước không tồn tại.');
		if (e.target === input.id || e.source === outputs[0].id)
			throw Error('Bước kích hoạt phải đứng đầu và bước kết quả phải đứng cuối.');
	}
	const edges = forward(flow);
	const used = reach(edges, input.id);
	const waiting = new Map([...used].map((id) => [id, 0]));
	const live = edges.filter((e) => used.has(e.source));
	for (const e of live) waiting.set(e.target, waiting.get(e.target)! + 1);
	const queue = nodes.filter((n) => waiting.get(n.id) === 0);
	for (const node of queue)
		for (const e of live.filter((e) => e.source === node.id)) {
			waiting.set(e.target, waiting.get(e.target)! - 1);
			if (!waiting.get(e.target)) queue.push(byId.get(e.target)!);
		}
	if (queue.length !== used.size)
		throw Error('Phát hiện vòng lặp. Dùng node Lặp để chạy lại một nhóm bước.');
	return queue;
}
const required: Partial<Record<Kind, [keyof Step, string]>> = {
	ai: ['model', 'Chọn model'],
	http: ['url', 'Nhập URL'],
	code: ['code', 'Nhập mã'],
	subflow: ['workflow', 'Chọn luồng con']
};
/** Checks that the flow, or with `until` the part that step needs, has all it needs to run. */
export function plan(flow: Workflow, until?: string) {
	const path = ordered(flow);
	const edges = forward(flow);
	const scope = until ? reach(edges, until, true) : undefined;
	const active = path.filter((n) => !n.data.disabled && (!scope || scope.has(n.id)));
	if (until && !path.some((n) => n.id === until))
		throw Error('Bước này chưa được nối với bước kích hoạt.');
	for (const { id, data } of active) {
		const [field, message] = required[data.kind] ?? [];
		if (field && !String(data[field] ?? '').trim() && data.pin === undefined)
			throw Error(message + ' cho bước “' + data.label + '”.');
		if (data.kind === 'skill' && !until) {
			const next = reach(edges, id);
			if (!active.some((n) => n.data.kind === 'ai' && next.has(n.id)))
				throw Error('Đặt kỹ năng trước bước AI.');
		}
	}
	return path.map((n) => n.data);
}
/** The flow as the server runs it: AI after a CV skill gets the rules its Word and PDF export relies on. */
export function prepare(flow: Workflow): Workflow {
	const afterCV = (id: string, seen = new Set<string>()): boolean =>
		flow.edges.some((e) => {
			const source = e.target === id && flow.nodes.find((n) => n.id === e.source);
			if (!source || seen.has(source.id) || source.data.kind === 'ai') return false;
			seen.add(source.id);
			return isCVSkill(source.data) || afterCV(source.id, seen);
		});
	return {
		...flow,
		nodes: flow.nodes.map((n) => {
			if (n.data.kind !== 'ai') return n;
			const data = { ...n.data };
			delete data.instruction;
			if (!afterCV(n.id)) return { ...n, data };
			const prompt = data.prompt?.replace('Hỏi bổ sung nếu thiếu thông tin.', '');
			return { ...n, data: { ...data, prompt, instruction: cvInstruction } };
		})
	};
}
/** Earlier turns for the model. Turns that used the sample profile stay out of a real CV. */
export function historyOf(turns: Turn[], input: string) {
	if (input.startsWith(samplePrefix)) return [];
	return turns
		.filter((t) => !t.error && !t.input.startsWith(samplePrefix) && t.input && t.answer)
		.slice(-5)
		.flatMap((t) => [
			{ role: 'user', content: t.input },
			{ role: 'assistant', content: t.answer }
		]);
}
export const localModel = '__demo_report__';
export const localSkill = '__demo_growth__';
/** What one run of a step did. Steps run on the server have `received` and `result`, the others `input` and `output`. */
export type Trace = {
	nodeId?: string;
	sequence?: number;
	end?: number;
	status?: 'running' | 'success' | 'error';
	config?: Step;
	httpStatus?: number;
	received?: unknown[];
	/** Items by output port. A step with one output uses "main". */
	result?: Record<string, unknown[]>;
	pinned?: boolean;
	skipped?: boolean;
	truncated?: boolean;
	retried?: number;
	/** What code printed. */
	logs?: string;
	calls?: { name: string; arguments: unknown; output: unknown }[];
	tokens?: number;
	raw?: unknown;
	kind: string;
	label: string;
	start: number;
	ms: number;
	input?: unknown;
	output?: unknown;
	error?: string;
};
export const itemsOf = (event?: Trace) => event?.result && Object.values(event.result).flat();
export type Turn = {
	privateRun?: boolean;
	workflow?: Workflow;
	end?: number;
	status?: 'success' | 'error';
	id: string;
	flowId: string;
	thread: string;
	name: string;
	start: number;
	ms: number;
	input: string;
	answer: string;
	error?: string;
	trace: Trace[];
};
export type Reply = { response?: unknown; content?: string; tool_calls?: unknown[] };
const revenue = [80, 100, 120, 108, 135, 162];
function lookup(month: number) {
	if (month < 2 || month > 6) throw Error('Dữ liệu mẫu hỗ trợ tháng 2 đến tháng 6.');
	return { month, previous: revenue[month - 2], current: revenue[month - 1], unit: 'triệu đồng' };
}
function growth(row: ReturnType<typeof lookup>) {
	const delta = row.current - row.previous;
	return { ...row, delta, percent: Number(((100 * delta) / row.previous).toFixed(2)) };
}
/** Runs the built-in templates, a single line of steps, in the browser. */
export async function execute(
	flow: Workflow,
	input: string,
	complete: (body: object) => Promise<string | Reply>,
	report: (trace: Trace) => void,
	previous: Turn[] = [],
	started?: (trace: Trace) => void,
	signal?: AbortSignal
) {
	const series: Partial<Record<'weather' | 'air', Series>> = {};
	let analysis: ReturnType<typeof trends> | undefined;
	let summary: ReturnType<typeof summarize> | undefined;
	let text = input;
	let skills: string[] = [];
	let row: ReturnType<typeof lookup> | undefined;
	let stats: ReturnType<typeof growth> | undefined;
	const context = previous.filter((t) => !t.error).slice(-5);
	const messages = context.flatMap((t) => [
		{ role: 'user', content: t.input },
		{ role: 'assistant', content: t.answer }
	]);
	let path: Block[];
	try {
		plan(flow);
		path = ordered(flow);
	} catch (e) {
		report({
			kind: 'validation',
			status: 'error',
			end: Date.now(),
			sequence: 0,
			label: 'Kiểm tra luồng',
			start: Date.now(),
			ms: 0,
			input: flow.name,
			error: String(e)
		});
		throw e;
	}
	for (const [i, node] of path.entries()) {
		const step = node.data;
		const event: Trace = {
			nodeId: node.id,
			sequence: i + 1,
			status: 'running',
			config: { ...step },
			kind: step.kind,
			label: step.label,
			start: Date.now(),
			ms: 0,
			input: text
		};
		try {
			started?.({ ...event });
			if (signal?.aborted) throw Error('Đã dừng lượt chạy.');
			if (step.kind === 'tool' && step.source) {
				const url = sourceUrl(step.source);
				event.input = { url, method: 'GET' };
				const r = await fetch(url, {
					signal: AbortSignal.any([AbortSignal.timeout(60000), ...(signal ? [signal] : [])]),
					credentials: 'omit'
				});
				event.httpStatus = r.status;
				if (!r.ok) {
					event.raw = await r.text();
					throw Error('Open-Meteo HTTP ' + r.status);
				}
				const data: Series = await r.json();
				event.raw = data;
				series[step.source] = data;
				event.output = {
					grid: [data.latitude, data.longitude],
					hours: data.hourly.time.length,
					used: 168,
					from: data.hourly.time[0],
					to: data.hourly.time[167]
				};
			} else if (
				step.kind === 'skill' &&
				step.skill === 'hanoi-week' &&
				(flow.template ?? flow.id) === hanoiId
			) {
				event.input = {
					skill: step.skill,
					period: '7 ngày trọn vẹn UTC+7',
					sources: path
						.slice(0, i)
						.filter((n) => n.data.source)
						.map((n) => n.id)
				};
				if (!series.weather || !series.air) throw Error('Cần đủ hai nguồn dữ liệu.');
				summary = summarize(series.weather, series.air, Date.now());
				event.output = summary;
				text = input + '\n' + JSON.stringify({ facts: summary.facts, days: summary.days });
			} else if (
				step.kind === 'skill' &&
				step.skill === 'hanoi-trends' &&
				(flow.template ?? flow.id) === hanoiId
			) {
				if (!summary) throw Error('Thiếu dữ liệu thống kê tuần.');
				event.input = { skill: step.skill, days: summary.days, week: summary.week };
				analysis = trends(summary);
				event.output = analysis;
				text +=
					'\n' + JSON.stringify({ comparison: analysis.comparison, exposure: analysis.exposure });
			} else if (step.kind === 'tool') {
				const lastLookup = context.at(-1)?.trace.find((t) => t.kind === 'tool')?.output as
					| { month: number }
					| undefined;
				const explicit = input.match(/tháng\s*(\d+)/i)?.[1];
				const month = explicit
					? Number(explicit)
					: input.toLowerCase().includes('trước') && lastLookup
						? lastLookup.month - 1
						: NaN;
				event.input = { tool: 'lookup_revenue', month, source: 'Dữ liệu mẫu cục bộ' };
				if (!Number.isInteger(month))
					throw Error('Hãy nhập tháng cụ thể, ví dụ “Doanh thu tháng 5?”.');
				row = lookup(month);
				event.output = row;
				text = JSON.stringify(row);
			} else if (step.kind === 'skill') {
				if (step.skill === localSkill) {
					if (!row) throw Error('Cần tra cứu doanh thu trước khi tính tăng trưởng.');
					event.input = { skill: 'growth_rate', row };
					stats = growth(row);
					event.output = stats;
					text = input + '\nDữ liệu mẫu: ' + JSON.stringify(stats);
				} else {
					if (!step.skill) throw Error('Thiếu mã kỹ năng.');
					skills.push(step.skill);
					event.input = { skill_id: step.skill };
					event.output = 'Đã chọn cho yêu cầu AI kế tiếp. Chưa xác nhận thực thi trên máy chủ.';
				}
			} else if (step.kind === 'ai') {
				const resume = path
					.slice(0, i)
					.some((n) => isCVSkill(n.data) && skills.includes(n.data.skill ?? ''));
				const prompt = resume
					? [step.prompt?.replace('Hỏi bổ sung nếu thiếu thông tin.', ''), cvInstruction]
							.filter(Boolean)
							.join('\n')
					: step.prompt;
				const body = {
					model: step.model,
					stream: false,
					skill_ids: skills.length ? skills : undefined,
					messages: [
						...(prompt ? [{ role: 'system', content: prompt }] : []),
						...(summary || (resume && input.startsWith(samplePrefix))
							? []
							: resume
								? context
										.filter((t) => !t.input.startsWith(samplePrefix))
										.flatMap((t) => [
											{ role: 'user', content: t.input },
											{ role: 'assistant', content: t.answer }
										])
								: messages),
						{ role: 'user', content: text }
					]
				};
				event.input = body;
				if (step.model === localModel) {
					if (!stats || skills.length)
						throw Error('Chế độ mẫu cần bước tính tăng trưởng và không hỗ trợ skill bên ngoài.');
					const { month, current, previous, delta, percent } = stats;
					text =
						'Tháng ' +
						month +
						' đạt ' +
						current +
						' triệu đồng, ' +
						(delta >= 0 ? 'tăng ' : 'giảm ') +
						Math.abs(delta) +
						' triệu đồng (' +
						Math.abs(percent) +
						'%) so với tháng ' +
						(month - 1) +
						' (' +
						previous +
						' triệu đồng).';
					event.output = { mode: 'Mẫu cục bộ, không gọi LLM', content: text };
				} else {
					const reply = await complete(body);
					event.output = reply;
					if (typeof reply !== 'string' && reply?.tool_calls?.length)
						throw Error(
							'Model yêu cầu gọi công cụ. Xem tool_calls trong trace. Công cụ chưa được thực thi.'
						);
					text = typeof reply === 'string' ? reply : (reply?.content ?? '');
					if (!text) throw Error('Model không trả về nội dung.');
				}
				skills = [];
			} else if (step.kind === 'output' && (flow.template ?? flow.id) === hanoiId) {
				if (!summary) throw Error('Thiếu thống kê Hà Nội.');
				text = evaluate(summary, text);
				if (analysis) text += '\n' + analysis.comparison + '\n' + analysis.exposure;
				event.output = {
					formats: ['html', 'docx', 'xlsx', 'pptx'],
					filename: 'Ha-Noi-' + summary.days[6].day + '.html',
					highlights: text
				};
			} else if (step.kind === 'output' && path.some((n) => isCVSkill(n.data)))
				event.output = { content: text, formats: ['docx', 'pdf'] };
			else event.output = text;
		} catch (e) {
			event.error = signal?.aborted ? 'Đã dừng lượt chạy.' : String(e);
			throw signal?.aborted ? Error(event.error) : e;
		} finally {
			event.end = Date.now();
			event.ms = event.end - event.start;
			event.status = event.error ? 'error' : 'success';
			report(event);
		}
	}
	return text;
}
