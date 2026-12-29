import { expect, test } from 'vitest';
import { tidy } from './canvas';
import { parseWorkflow, serialize, upgrade } from './exchange';
import { fieldsOf, rename, render, resolve, rootOf } from './expression';
import {
	forward,
	historyOf,
	ordered,
	plan,
	portsOf,
	prepare,
	type Block,
	type Kind,
	type Step,
	type Turn,
	type Workflow
} from './workflow';

type Link = [string, string, string?];
function flow(steps: Record<string, Partial<Step> & { kind: Kind }>, links: Link[]): Workflow {
	return {
		id: 'x',
		name: 'Test',
		nodes: Object.entries(steps).map(([id, data], i) => ({
			id,
			position: { x: i, y: 0 },
			data: { label: id, ...data }
		})),
		edges: links.map(([source, target, sourceHandle], i) => ({
			id: String(i),
			source,
			target,
			sourceHandle
		}))
	};
}
const looping = flow(
	{
		in: { kind: 'input' },
		loop: { kind: 'loop' },
		body: { kind: 'set', value: 'x' },
		out: { kind: 'output' }
	},
	[
		['in', 'loop'],
		['loop', 'out', 'done'],
		['loop', 'body', 'loop'],
		['body', 'loop']
	]
);
let ids = 0;
const block = (data: Step, x: number): Block => ({
	id: 'n' + ++ids,
	position: { x, y: 0 },
	data
});

test('a loop may lead back only to its loop step', () => {
	expect(forward(looping).map((e) => e.id)).toEqual(['0', '1', '2']);
	expect(ordered(looping)).toHaveLength(4);
	const wrong = structuredClone(looping);
	wrong.nodes[1].data.kind = 'merge';
	expect(() => ordered(wrong)).toThrow('Phát hiện vòng lặp');
});
test('notes and loose steps do not stop a workflow, missing settings do', () => {
	const f = structuredClone(looping);
	f.nodes.push(block({ kind: 'note', label: 'n' }, 0), block({ kind: 'http', label: 'h' }, 0));
	expect(plan(f)).toHaveLength(4);
	f.edges.push({ id: 'e', source: 'in', target: f.nodes.at(-1)!.id });
	expect(() => plan(f)).toThrow('Nhập URL');
	expect(plan(f, 'body')).toBeTruthy();
	expect(() => plan(looping, 'gone')).toThrow('chưa được nối');
});
test('ports follow the settings of a step', () => {
	const rules: Step['rules'] = [
		{ op: 'equals', right: 'A' },
		{ op: 'empty', right: '' }
	];
	expect(portsOf({ kind: 'switch', label: '', rules, onError: 'branch' })).toEqual([
		{ id: 'r0', label: 'A' },
		{ id: 'r1', label: 'rỗng' },
		{ id: 'else', label: 'Còn lại' },
		{ id: 'error', label: 'Lỗi' }
	]);
	expect(portsOf({ kind: 'stop', label: '' })).toEqual([]);
});
test('tidy gives each step its own place, left to right', () => {
	const placed = tidy(looping);
	const [start, loop, body, out] = placed.map((n) => n.position);
	expect(start.x).toBeLessThan(loop.x);
	expect(body.x).toBeGreaterThan(loop.x);
	expect(body.y).toBeGreaterThan(out.y);
	expect(new Set(placed.map((n) => n.position.x + ':' + n.position.y)).size).toBe(4);

	const extra = structuredClone(looping);
	extra.nodes.push(block({ kind: 'note', label: 'n' }, 0), block({ kind: 'set', label: 's' }, 0));
	const [note, loose] = tidy(extra).slice(-2);
	expect(note.position.y).toBeLessThan(0);
	expect(loose.position.y).toBeGreaterThan(body.y);
});
test('expressions preview paths and follow renamed steps', () => {
	const scope = {
		items: [{ a: [{ 'tên b': 1 }] }],
		nodes: new Map<string, unknown[]>([['Bước 1', ['{"k":"v"}']]])
	};
	expect(resolve('$json.a[0]["tên b"]', scope)).toBe(1);
	expect(render('{{name}} {{ $node["Bước 1"].json.k }} {{ $index }}', scope)).toBe('{{name}} v 0');
	for (const bad of ['$json.constructor', '$json.a.push', '$json.a()', '$env.KEY', '$json.a[9]'])
		expect(() => resolve(bad, scope)).toThrow();
	expect(fieldsOf(scope.items[0])).toEqual([
		'$json',
		'$json.a',
		'$json.a[0]',
		'$json.a[0]["tên b"]'
	]);
	expect(rootOf('A "b"')).toBe('$node[\'A "b"\'].json');
	const step = { fields: [{ value: '{{ $node["Bước 1"].json.k }}' }] };
	expect(rename(step, 'Bước 1', 'Mới').fields[0].value).toBe('{{ $node["Mới"].json.k }}');
});
test('files carry loops and settings but no credentials, tools or pinned data', () => {
	const f = structuredClone(looping);
	f.nodes[2].data = {
		kind: 'http',
		label: 'Gọi',
		method: 'POST',
		url: 'https://a.test',
		headers: { 'X-Key': 'secret' },
		credential: 'c1',
		pin: ['private'],
		onError: 'continue',
		retries: 2
	};
	const text = JSON.stringify(serialize(f));
	expect(text).not.toMatch(/c1|private/);
	const copy = parseWorkflow(text, block);
	expect(copy.edges.map((e) => e.sourceHandle)).toEqual([undefined, 'done', 'loop', undefined]);
	expect(copy.nodes[2].data).toMatchObject({ onError: 'continue', retries: 2, method: 'POST' });

	const raw = serialize(f);
	(raw.nodes[2].data as Step).tools = ['mail'];
	(raw.nodes[2].data as Step).credential = 'stolen';
	const data = parseWorkflow(JSON.stringify(raw), block).nodes[2].data;
	expect(data.tools ?? data.credential).toBeUndefined();
	for (const patch of [{ kind: 'eval' }, { retries: 'x' }, { headers: { a: 1 } }]) {
		const bad = structuredClone(raw);
		Object.assign(bad.nodes[2].data, patch);
		expect(() => parseWorkflow(JSON.stringify(bad), block)).toThrow();
	}
});
test('earlier IF steps keep their condition', () => {
	const old = { kind: 'if', label: 'IF', left: 'a', op: 'gt', right: '1', continueOnError: true };
	expect(upgrade(old as unknown as Step)).toEqual({
		kind: 'if',
		label: 'IF',
		conditions: [{ left: 'a', op: 'gt', right: '1' }],
		onError: 'continue'
	});
});
test('only AI that follows a CV skill gets the CV rules', () => {
	const f = flow(
		{
			in: { kind: 'input' },
			cv: { kind: 'skill', skill: 'xfyun-resume' },
			a: { kind: 'ai', model: 'm', prompt: 'Soạn. Hỏi bổ sung nếu thiếu thông tin.' },
			b: { kind: 'ai', model: 'm' },
			out: { kind: 'output' }
		},
		[
			['in', 'cv'],
			['cv', 'a'],
			['a', 'b'],
			['b', 'out']
		]
	);
	const [, , a, b] = prepare(f).nodes.map((n) => n.data);
	expect(a.instruction).toBeTruthy();
	expect(a.prompt).toBe('Soạn. ');
	expect(b.instruction).toBeUndefined();
	expect(prepare(prepare(f))).toEqual(prepare(f));
});
test('history leaves out failed turns', () => {
	const turn = (input: string, error?: string) => ({ input, answer: 'r', error }) as Turn;
	expect(historyOf([turn('a'), turn('b', 'lỗi')], 'c')).toEqual([
		{ role: 'user', content: 'a' },
		{ role: 'assistant', content: 'r' }
	]);
});
