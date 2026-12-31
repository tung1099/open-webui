import type { Readable } from 'svelte/store';
import type { Credential, SavedWorkflow, WorkflowAccess } from '$lib/apis/workflows';
import {
	forward,
	ordered,
	portsOf,
	type Block,
	type Kind,
	type Step,
	type Trace,
	type Workflow
} from './workflow';

/** Where a new step goes: on an edge, or after a port (`parallel` adds another branch there). */
export type Anchor = { id: string; handle?: string | null; edge?: string; parallel?: boolean };
/** Shared by the workspace with the nodes and edges it draws. */
export type Canvas = {
	readonly: Readable<boolean>;
	/** The latest run of each step. */
	runs: Readable<Map<string, Trace>>;
	/** Items that left each port in the last run, by step id and port. */
	counts: Readable<Map<string, number>>;
	focus: Readable<string>;
	add: (anchor: Anchor) => void;
	open: (id: string) => void;
	remove: (id: string) => void;
	duplicate: (id: string) => void;
	toggle: (id: string) => void;
	runTo: (id: string) => void;
	unlink: (edge: string) => void;
	update: (id: string, patch: Partial<Step>) => void;
};
/** What the node form offers to choose from. */
export type Resources = {
	models: { name?: string; id: string }[];
	tools: { name?: string; id: string }[];
	credentials: Credential[];
	/** Other workflows of this user that can run on the server. */
	flows: SavedWorkflow[];
	/** This workflow as it was last saved. */
	saved?: SavedWorkflow;
	access: WorkflowAccess;
};
export type ResourceContext = {
	resources: Readable<Resources>;
	manageKeys: () => void;
	renewHook: () => void;
	/** Only for an admin: MCP servers are shared by the whole site. */
	addServer?: () => void;
};
export const looks: Record<Kind, { icon: string; color: string; name: string }> = {
	input: { icon: '↗', color: '#059669', name: 'Kích hoạt' },
	tool: { icon: '⌕', color: '#0d9488', name: 'Công cụ' },
	skill: { icon: '◇', color: '#d97706', name: 'Kỹ năng' },
	ai: { icon: 'AI', color: '#7c3aed', name: 'AI Agent' },
	http: { icon: '⇄', color: '#2563eb', name: 'HTTP Request' },
	code: { icon: '{ }', color: '#ca8a04', name: 'Code' },
	if: { icon: '⑂', color: '#16a34a', name: 'IF' },
	switch: { icon: '⋔', color: '#0891b2', name: 'Switch' },
	filter: { icon: '▽', color: '#4f46e5', name: 'Filter' },
	set: { icon: '✎', color: '#db2777', name: 'Edit Fields' },
	list: { icon: '☰', color: '#ea580c', name: 'Danh sách' },
	merge: { icon: '⑃', color: '#0d9488', name: 'Merge' },
	loop: { icon: '↻', color: '#0369a1', name: 'Lặp' },
	wait: { icon: '◷', color: '#64748b', name: 'Wait' },
	subflow: { icon: '⧉', color: '#c2410c', name: 'Luồng con' },
	mail: { icon: '✉', color: '#dc2626', name: 'Đọc email' },
	sendmail: { icon: '➤', color: '#2563eb', name: 'Gửi email' },
	mcp: { icon: '✦', color: '#9333ea', name: 'Công cụ MCP' },
	stop: { icon: '⊘', color: '#dc2626', name: 'Dừng và báo lỗi' },
	output: { icon: '◎', color: '#0284c7', name: 'Kết quả' },
	note: { icon: '✐', color: '#a16207', name: 'Ghi chú' }
};
export const COLUMN = 220;
export const ROW = 180;
/** Positions that read left to right, with each further port of a step on a lower row. */
export function tidy(flow: Workflow): Block[] {
	const edges = forward(flow);
	const cells = new Map<string, { column: number; row: number }>();
	const taken = new Set<string>();
	for (const node of ordered(flow)) {
		const sources = edges.flatMap((e) => {
			const from = e.target === node.id && cells.get(e.source);
			if (!from) return [];
			const ports = portsOf(flow.nodes.find((n) => n.id === e.source)!.data);
			const port = ports.findIndex((p) => p.id === (e.sourceHandle ?? undefined));
			return [{ column: from.column + 1, row: from.row + Math.max(port, 0) }];
		});
		const column = Math.max(0, ...sources.map((s) => s.column));
		let row = sources.length ? Math.min(...sources.map((s) => s.row)) : 0;
		while (taken.has(column + ':' + row)) row++;
		taken.add(column + ':' + row);
		cells.set(node.id, { column, row });
	}
	const bottom = 1 + Math.max(...[...cells.values()].map((c) => c.row));
	let noteX = 0;
	let looseX = 0;
	return flow.nodes.map((n) => {
		const cell = cells.get(n.id);
		if (cell) return { ...n, position: { x: cell.column * COLUMN, y: 100 + cell.row * ROW } };
		// Notes go in a row above the flow, steps that are not connected in a row below it.
		if (n.data.kind === 'note') {
			const position = { x: noteX, y: 20 - (n.data.height ?? 100) };
			noteX += (n.data.width ?? 220) + 30;
			return { ...n, position };
		}
		const position = { x: looseX, y: 100 + bottom * ROW };
		looseX += COLUMN;
		return { ...n, position };
	});
}
