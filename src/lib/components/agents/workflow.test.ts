import { test, expect } from 'vitest';
import { execute, plan, type Workflow, type Step } from './workflow';
function chain(...kinds: Step['kind'][]): Workflow {
	return {
		id: '1',
		name: 'Test',
		nodes: kinds.map((kind, i) => ({
			id: String(i),
			position: { x: i, y: 0 },
			data: { kind, label: kind, model: 'test', skill: 'report' }
		})),
		edges: kinds
			.slice(1)
			.map((_, i) => ({ id: String(i), source: String(i), target: String(i + 1) }))
	};
}
test('only the next model receives skills and its answer feeds the following model', async () => {
	const requests: object[] = [];
	const result = await execute(
		chain('input', 'skill', 'ai', 'ai', 'output'),
		'start',
		async (body) => {
			requests.push(body);
			return String(requests.length);
		},
		() => {}
	);
	expect(result).toBe('2');
	expect(requests[0]).toMatchObject({ skill_ids: ['report'] });
	expect(requests[1]).toMatchObject({
		skill_ids: undefined,
		messages: [{ role: 'user', content: '1' }]
	});
});
test('rejects disconnected, cyclic, branching and unused skill paths', () => {
	const flow = chain('input', 'ai', 'output');
	for (const target of ['0', 'missing']) {
		flow.edges[1].target = target;
		expect(() => plan(flow)).toThrow();
	}
	flow.edges[1].source = '0';
	expect(() => plan(flow)).toThrow();
	expect(() => plan(chain('input', 'ai', 'skill', 'output'))).toThrow();
});
import { localSkill, localModel, type Trace, type Turn } from './workflow';
test('local report follows month context, records actual values and requires no LLM', async () => {
	const flow = chain('input', 'tool', 'skill', 'ai', 'output');
	flow.nodes[2].data.skill = localSkill;
	flow.nodes[3].data.model = localModel;
	const trace: Trace[] = [];
	const fail = async () => {
		throw Error('unexpected request');
	};
	const answer = await execute(flow, 'tháng 5', fail, (t) => trace.push(t));
	expect(answer).toContain('25%');
	expect(trace.map((t) => t.kind)).toEqual(['input', 'tool', 'skill', 'ai', 'output']);
	expect(trace[2].output).toMatchObject({ delta: 27 });
	const prior = { input: 'tháng 5', answer, trace } as Turn;
	expect(await execute(flow, 'Còn tháng trước?', fail, () => {}, [prior])).toContain('giảm 12');
	await expect(execute(flow, 'tháng 9', fail, (t) => trace.push(t))).rejects.toThrow();
	expect(trace.at(-1)?.error).toContain('Dữ liệu mẫu');
});
test('retains requested tool calls on failure without claiming execution', async () => {
	const trace: Trace[] = [];
	const calls = [{ function: { name: 'search', arguments: '{}' } }];
	await expect(
		execute(
			chain('input', 'ai', 'output'),
			'a',
			async () => ({ tool_calls: calls }),
			(t) => trace.push(t)
		)
	).rejects.toThrow();
	expect(trace.at(-1)?.output).toEqual({ tool_calls: calls });
});
