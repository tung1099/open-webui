import { test, expect } from 'vitest';
import { serialize, parseWorkflow, redact } from './exchange';
import { ordered, execute, type Step, type Trace, type Workflow } from './workflow';
import { hanoiId, hanoiSteps } from './hanoi';
let seq = 0;
function node(data: Step, x: number) {
	return { id: String(++seq), position: { x, y: 12 }, data };
}
const nodes = hanoiSteps('model').map(node);
const flow: Workflow = {
	id: hanoiId,
	name: 'Hanoi',
	nodes: [...nodes].reverse(),
	edges: nodes.slice(1).map((n, i) => ({ id: 'e' + i, source: nodes[i].id, target: n.id }))
};
test('portable flow preserves template and execution order while creating independent ids', () => {
	const copy = parseWorkflow(JSON.stringify(serialize(flow)), node);
	expect(copy.id).not.toEqual(flow.id);
	expect(copy.template).toBe(hanoiId);
	expect(ordered(copy).map((n) => n.data)).toEqual(hanoiSteps('model'));
	expect(copy.nodes[1].position).toEqual(flow.nodes[1].position);
});
test('rejects invalid version, cycles, invalid tools and missing endpoints', () => {
	for (const patch of [{ version: 2 }, { edges: [] }, { nodes: [] }, { template: 'custom' }])
		expect(() => parseWorkflow(JSON.stringify({ ...serialize(flow), ...patch }), node)).toThrow();
	const bad = structuredClone(serialize(flow));
	bad.edges[0].target = bad.edges[0].source;
	expect(() => parseWorkflow(JSON.stringify(bad), node)).toThrow();
});
test('redacts known credentials but keeps usage counters', () => {
	expect(
		redact({ authorization: 'secret', nested: ['Bearer xyz'], usage: { total_tokens: 2 } })
	).toEqual({ authorization: '[ẩn]', nested: ['Bearer [ẩn]'], usage: { total_tokens: 2 } });
});
test('records identifiers, timings and failures by execution order', async () => {
	const nodes = [
		node({ kind: 'input', label: 'in' }, 0),
		node({ kind: 'ai', model: 'x', label: 'ai' }, 1),
		node({ kind: 'output', label: 'out' }, 2)
	];
	const events: Trace[] = [];
	const f = {
		...flow,
		id: 'x',
		nodes,
		edges: nodes.slice(1).map((n, i) => ({ id: String(i), source: nodes[i].id, target: n.id }))
	};
	await expect(
		execute(
			f,
			'hello',
			async () => {
				throw Error('offline');
			},
			(e) => events.push(e)
		)
	).rejects.toThrow();
	expect(events[1]).toMatchObject({
		status: 'error',
		nodeId: nodes[1].id,
		sequence: 2,
		error: 'Error: offline'
	});
	expect(events[1].end).toBeGreaterThanOrEqual(events[1].start);
});
