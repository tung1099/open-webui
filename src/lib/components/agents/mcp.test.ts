import { expect, it } from 'vitest';
import { serialize, parseWorkflow } from './exchange';
import { argumentsFor, inputsOf, mcpSample, setups, type McpTool } from './mcp';
import type { Block } from './workflow';

const url = 'http://127.0.0.1:8080/api/v1/workflows/mcp';

it('gives every app the address and the key', () => {
	for (const setup of setups(url, 'agent_x')) {
		expect(setup.text).toContain(url);
		expect(setup.text).toContain('Bearer agent_x');
	}
});
it('allows plain HTTP in mcp-remote only for another machine', () => {
	const desktop = (address: string) =>
		setups(address, 'k').find((s) => s.app === 'Claude Desktop')!.text;
	expect(desktop(url)).not.toContain('--allow-http');
	expect(desktop('https://ai.example.com/mcp')).not.toContain('--allow-http');
	expect(desktop('http://192.168.1.5:8080/mcp')).toContain('--allow-http');
});
it('starts a trial run with every field', () => {
	const sample = mcpSample([
		{ name: 'days', type: 'number' },
		{ name: 'shop', type: 'text' }
	]);
	expect(JSON.parse(sample)).toEqual({ days: 0, shop: '' });
});
it('keeps MCP settings in a file and refuses broken ones', () => {
	const flow = (mcp: unknown) =>
		({
			id: 'f',
			name: 'Đơn',
			nodes: [
				{ id: 'a', position: { x: 0, y: 0 }, data: { kind: 'input', label: 'Vào', mcp } },
				{ id: 'b', position: { x: 9, y: 0 }, data: { kind: 'output', label: 'Ra' } }
			],
			edges: [{ id: 'e', source: 'a', target: 'b' }]
		}) as unknown as Parameters<typeof serialize>[0];
	const read = (mcp: unknown) =>
		parseWorkflow(
			JSON.stringify(serialize(flow(mcp))),
			(data, x) => ({ id: 'n' + x, position: { x, y: 0 }, data }) as Block
		).nodes[0].data.mcp;
	const mcp = { description: 'Xem đơn', fields: [{ name: 'days', type: 'number' }] };
	expect(read(mcp)).toEqual(mcp);
	expect(() => read({ description: 'x', fields: [{ name: 'a', type: 'date' }] })).toThrow();
	expect(() => read({ fields: [] })).toThrow();
});
const search: McpTool = {
	name: 'search',
	parameters: {
		properties: {
			q: { type: 'string', description: 'Từ khóa' },
			max: { anyOf: [{ type: 'integer' }, { type: 'null' }], default: 5 },
			sort: { type: 'string', enum: ['new', 'old'] },
			tags: { type: 'array' },
			repo: { anyOf: [{ type: 'string' }, { type: 'array' }] }
		},
		required: ['q']
	}
};
it('describes what a tool asks for', () => {
	expect(inputsOf(search).map((i) => [i.name, i.required, i.hint, i.long])).toEqual([
		['q', true, '', false],
		['max', false, 'Số, mặc định 5', false],
		['sort', false, '', false],
		['tags', false, 'Danh sách JSON: ["a", "b"]', true],
		['repo', false, '', false]
	]);
	expect(inputsOf(search)[2].choices).toEqual(['new', 'old']);
	expect(inputsOf({ name: 'ping', parameters: {} })).toEqual([]);
	expect(inputsOf(undefined, ['q'])[0].name).toBe('q');
	expect(inputsOf(search, ['q', 'old']).map((i) => i.name)).toEqual([
		'q',
		'max',
		'sort',
		'tags',
		'repo',
		'old'
	]);
});
it('keeps arguments the next tool also takes', () => {
	expect(argumentsFor(search, { max: '3', other: 'x' })).toEqual({ max: '3', q: '{{ $json }}' });
	expect(argumentsFor(search, { q: 'a' })).toEqual({ q: 'a' });
	expect(argumentsFor(undefined, { q: 'a' })).toEqual({ q: 'a' });
});
it('leaves the server and tool of an MCP step out of a file', () => {
	const step = {
		kind: 'mcp',
		label: 'M',
		server: 'server:mcp:x',
		tool: 't',
		arguments: { q: 'a' }
	};
	const node = (id: string, x: number, data: object) => ({ id, position: { x, y: 0 }, data });
	const file = serialize({
		id: 'f',
		name: 'F',
		nodes: [
			node('a', 0, { kind: 'input', label: 'Vào' }),
			node('m', 9, step),
			node('b', 18, { kind: 'output', label: 'Ra' })
		],
		edges: [
			{ id: '1', source: 'a', target: 'm' },
			{ id: '2', source: 'm', target: 'b' }
		]
	} as unknown as Parameters<typeof serialize>[0]);
	const read = parseWorkflow(
		JSON.stringify(file),
		(data, x) => ({ id: 'n' + x, position: { x, y: 0 }, data }) as Block
	);
	expect(read.nodes[1].data).toEqual({ kind: 'mcp', label: 'M', arguments: { q: 'a' } });
});
