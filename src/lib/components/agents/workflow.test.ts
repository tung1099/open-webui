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
