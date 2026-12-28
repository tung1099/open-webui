import type { Node, Edge } from '@xyflow/svelte';
export type Step = {
	kind: 'input' | 'skill' | 'ai' | 'output';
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
export async function execute(
	flow: Workflow,
	input: string,
	complete: (body: object) => Promise<string>,
	report: (label: string) => void
) {
	let text = input;
	let skills: string[] = [];
	for (const step of plan(flow)) {
		report(step.label);
		if (step.kind === 'skill' && step.skill) skills.push(step.skill);
		if (step.kind === 'ai') {
			text = await complete({
				model: step.model,
				stream: false,
				skill_ids: skills.length ? skills : undefined,
				messages: [
					...(step.prompt ? [{ role: 'system', content: step.prompt }] : []),
					{ role: 'user', content: text }
				]
			});
			if (!text) throw Error('Model không trả về nội dung.');
			skills = [];
		}
	}
	return text;
}
