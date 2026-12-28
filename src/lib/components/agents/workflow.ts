import type { Node, Edge } from '@xyflow/svelte';
export type Step = {
	kind: 'input' | 'tool' | 'skill' | 'ai' | 'output';
	label: string;
	model?: string;
	prompt?: string;
	skill?: string;
};
export type Block = Node<Step>;
export type Workflow = { id: string; name: string; nodes: Block[]; edges: Edge[] };
export function plan({ nodes, edges }: Workflow) {
	const input = nodes.filter((n) => n.data.kind === 'input');
	if (
		input.length !== 1 ||
		nodes.filter((n) => n.data.kind === 'output').length !== 1 ||
		edges.length !== nodes.length - 1
	)
		throw Error('Cần một đường nối duy nhất từ đầu vào tới kết quả.');
	const steps: Step[] = [];
	let current: Block | undefined = input[0];
	const seen = new Set<string>();
	while (current) {
		if (seen.has(current.id)) throw Error('Phát hiện vòng lặp.');
		seen.add(current.id);
		steps.push(current.data);
		const next = edges.filter((e) => e.source === current?.id);
		if (next.length > 1) throw Error('Mỗi bước chỉ có một đầu ra.');
		current = nodes.find((n) => n.id === next[0]?.target);
	}
	if (steps.length !== nodes.length || steps.at(-1)?.kind !== 'output')
		throw Error('Kiểm tra lại các bước chưa nối và hướng mũi tên.');
	if (!steps.some((s) => s.kind === 'ai') || steps.some((s) => s.kind === 'ai' && !s.model))
		throw Error('Chọn model cho mỗi bước AI.');
	if (steps.findLastIndex((s) => s.kind === 'skill') > steps.findLastIndex((s) => s.kind === 'ai'))
		throw Error('Đặt kỹ năng trước bước AI.');
	return steps;
}
export const localModel = '__demo_report__';
export const localSkill = '__demo_growth__';
export type Trace = {
	kind: string;
	label: string;
	start: number;
	ms: number;
	input: unknown;
	output?: unknown;
	error?: string;
};
export type Turn = {
	privateRun?: boolean;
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
export type Reply = { content?: string; tool_calls?: unknown[] };
const revenue = [80, 100, 120, 108, 135, 162];
function lookup(month: number) {
	if (month < 2 || month > 6) throw Error('Dữ liệu mẫu hỗ trợ tháng 2 đến tháng 6.');
	return { month, previous: revenue[month - 2], current: revenue[month - 1], unit: 'triệu đồng' };
}
function growth(row: ReturnType<typeof lookup>) {
	const delta = row.current - row.previous;
	return { ...row, delta, percent: Number(((100 * delta) / row.previous).toFixed(2)) };
}
export async function execute(
	flow: Workflow,
	input: string,
	complete: (body: object) => Promise<string | Reply>,
	report: (trace: Trace) => void,
	previous: Turn[] = []
) {
	let text = input;
	let skills: string[] = [];
	let row: ReturnType<typeof lookup> | undefined;
	let stats: ReturnType<typeof growth> | undefined;
	const context = previous.filter((t) => !t.error).slice(-5);
	const messages = context.flatMap((t) => [
		{ role: 'user', content: t.input },
		{ role: 'assistant', content: t.answer }
	]);
	let steps: Step[];
	try {
		steps = plan(flow);
	} catch (e) {
		report({
			kind: 'validation',
			label: 'Kiểm tra luồng',
			start: Date.now(),
			ms: 0,
			input: flow.name,
			error: String(e)
		});
		throw e;
	}
	for (const step of steps) {
		const event: Trace = {
			kind: step.kind,
			label: step.label,
			start: Date.now(),
			ms: 0,
			input: text
		};
		try {
			if (step.kind === 'tool') {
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
				const body = {
					model: step.model,
					stream: false,
					skill_ids: skills.length ? skills : undefined,
					messages: [
						...(step.prompt ? [{ role: 'system', content: step.prompt }] : []),
						...messages,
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
			} else event.output = text;
		} catch (e) {
			event.error = String(e);
			throw e;
		} finally {
			event.ms = Date.now() - event.start;
			report(event);
		}
	}
	return text;
}
