<script lang="ts">
	import Inspector from './Inspector.svelte';
	import NodeDetail from './NodeDetail.svelte';
	import NodeForm from './NodeForm.svelte';
	import StepEdge from './StepEdge.svelte';
	import NoteNode from './NoteNode.svelte';
	import Credentials from './Credentials.svelte';
	import McpConnection from './McpConnection.svelte';
	import McpServer from './McpServer.svelte';
	import { mcpSample } from './mcp';
	import Runs from './Runs.svelte';
	import Switch from '$lib/components/common/Switch.svelte';
	import {
		COLUMN,
		ROW,
		tidy,
		type Anchor,
		type Canvas,
		type ResourceContext,
		type Resources
	} from './canvas';
	import { rename } from './expression';
	import {
		forward,
		historyOf,
		itemsOf,
		ordered,
		plan,
		portsOf,
		prepare,
		reach,
		type Trace
	} from './workflow';
	import { serialize, parseWorkflow, downloadJSON, redact, templateOf, upgrade } from './exchange';
	import {
		deleteWorkflow,
		getCredentials,
		getWorkflowAccess,
		getWorkflows,
		renewWorkflowWebhook,
		runWorkflow,
		saveWorkflow,
		setWorkflowActive,
		type SavedWorkflow,
		type WorkflowRun
	} from '$lib/apis/workflows';
	import { getTools } from '$lib/apis/tools';
	import { journal } from './journal';
	let template = 'custom';
	$: unavailable = $nodes.find(
		(n) =>
			n.data.kind === 'ai' &&
			!n.data.disabled &&
			n.data.pin === undefined &&
			n.data.model &&
			n.data.model !== localModel &&
			!$models?.some((m) => m.id === n.data.model)
	);
	let fileInput: HTMLInputElement;
	let inspect = false;
	let live: Trace[] = [];
	let loading = true;
	let frozen: Turn | undefined;
	const runs = writable(new Map<string, Trace>());
	const counts = writable(new Map<string, number>());
	$: runs.set(new Map(live.flatMap((e) => (e.nodeId ? [[e.nodeId, e]] : []))));
	$: counts.set(countItems(live));
	function countItems(events: Trace[]) {
		const total = new Map<string, number>();
		for (const e of events) {
			// A loop reports only what leaves it. Everything it received went through its body.
			const result = { ...e.result, ...(e.kind === 'loop' && { loop: e.received ?? [] }) };
			for (const [port, items] of Object.entries(result)) {
				const key = e.nodeId + ':' + port;
				total.set(key, (total.get(key) ?? 0) + items.length);
			}
		}
		return total;
	}
	const focus = writable('');
	$: focus.set(selected);
	const readonly = writable(false);
	$: readonly.set(busy || demo || hanoi);

	let side: HTMLElement;
	let fileError = '';
	$: view = preview($nodes, $edges);
	function preview(nodes: Block[], edges: Edge[]) {
		const flow = { id, name, nodes, edges };
		let path = nodes;
		let issue = '';
		try {
			path = ordered(flow);
			plan(flow);
		} catch (e) {
			issue = String(e);
		}
		return { path, issue };
	}
	let picking = false;
	let anchor: Anchor | undefined;
	let detail = '';
	let notice = '';
	$: if (!detail) notice = '';
	$: detailNode = $nodes.find((n) => n.id === detail);
	const nodeTypes = { step: StepNode, note: NoteNode };
	const edgeTypes = { default: StepEdge };
	setContext<Canvas>('canvas', {
		readonly,
		runs,
		counts,
		focus,
		add: pick,
		open: (key) => {
			if ($readonly) return;
			selected = key;
			detail = key;
		},
		remove,
		duplicate,
		toggle,
		runTo: (key) => run(key),
		unlink,
		update
	});
	const resources = writable<Resources>({
		models: [],
		tools: [],
		credentials: [],
		flows: [],
		access: { schedule: false, webhook: false }
	});
	let managingKeys = false;
	let connecting = false;
	let addingServer = false;
	setContext<ResourceContext>('resources', {
		resources,
		manageKeys: () => (managingKeys = true),
		renewHook: () => change(() => renewWorkflowWebhook(getAccessToken(), id)),
		addServer: $user?.role === 'admin' ? () => (addingServer = true) : undefined
	});
	$: resources.update((r) => ({
		...r,
		models: $models ?? [],
		flows: flows.filter((f) => f.id !== id && runsOnServer(f)),
		saved
	}));
	const runsOnServer = (flow: { data: { template?: string } }) =>
		!['demo-revenue', hanoiId].includes(flow.data.template ?? '');

	type Saved = { nodes: Block[]; edges: Edge[] };
	let past: Saved[] = [],
		future: Saved[] = [];
	let revision = 0;
	const current = (): Saved => {
		const { nodes, edges } = snapshot();
		return structuredClone({ nodes, edges });
	};
	/** Call before each change to the canvas. Typing in a form is left to the field's own undo. */
	function checkpoint() {
		past = [...past.slice(-49), current()];
		future = [];
	}
	function travel(from: Saved[], to: Saved[]) {
		const state = from.pop();
		if (!state || $readonly) return;
		to.push(current());
		$nodes = state.nodes;
		$edges = state.edges;
		past = past;
		future = future;
		revision++;
		if (!$nodes.some((n) => n.id === selected)) selected = '';
	}
	const undo = () => !$readonly && travel(past, future);
	const redo = () => !$readonly && travel(future, past);
	function keydown(e: KeyboardEvent) {
		if (!id || detail || managingKeys || addingServer) return;
		const command = e.ctrlKey || e.metaKey;
		const key = e.key.toLowerCase();
		if (command && key === 's') {
			e.preventDefault();
			if ($nodes.length && name.trim()) saveFlow();
			return;
		}
		if (command && key === 'enter') {
			e.preventDefault();
			run();
			return;
		}
		const at = e.target as HTMLElement;
		if ($readonly || at.closest('input, textarea, select, [contenteditable]')) return;
		if (command && (key === 'z' || key === 'y')) {
			e.preventDefault();
			if (key === 'y' || e.shiftKey) redo();
			else undo();
		} else if (at !== document.body && !at.closest('.svelte-flow')) return;
		else if (command && key === 'd') {
			e.preventDefault();
			if (selected) duplicate(selected);
		} else if (command || e.altKey) return;
		else if (key === 'delete' || key === 'backspace') {
			if (selected) remove(selected);
		} else if (key === 'd' && selected) toggle(selected);
		else if (key === 'n') {
			e.preventDefault();
			pick();
		}
	}
	function update(key: string, patch: Partial<Step>) {
		const before = $nodes.find((n) => n.id === key)?.data.label;
		if (patch.label && before && patch.label !== before) {
			const others = $nodes.filter((n) => n.id !== key);
			const label = unused(patch.label, others);
			// Expressions name steps, so they follow the new name.
			$nodes = $nodes.map((n) => ({ ...n, data: rename(n.data, before, label) }));
			patch = { ...patch, label };
		}
		$nodes = $nodes.map((n) => (n.id === key ? { ...n, data: { ...n.data, ...patch } } : n));
		const node = $nodes.find((n) => n.id === key);
		const ports = node ? portsOf(node.data).map((p) => p.id) : [];
		const kept = $edges.filter(
			(e) => e.source !== key || ports.includes(e.sourceHandle ?? undefined)
		);
		if (kept.length < $edges.length) $edges = kept;
	}
	function unused(wanted: string, among: Block[]) {
		const names = new Set(among.map((n) => n.data.label));
		let label = wanted;
		for (let i = 1; names.has(label); i++) label = wanted.replace(/ \d+$/, '') + ' ' + i;
		return label;
	}
	const middle = (key: string) =>
		$nodes.find((n) => n.id === key && !['input', 'output'].includes(n.data.kind));
	function toggle(key: string) {
		const node = middle(key);
		if (!node || $readonly) return;
		checkpoint();
		update(key, { disabled: node.data.disabled ? undefined : true });
	}
	function duplicate(key: string) {
		const node = middle(key);
		if (!node || $readonly) return;
		if (node.data.kind === 'note') return addNote(structuredClone(node.data));
		anchor = { id: key, handle: portsOf(node.data)[0]?.id };
		append(structuredClone(node.data));
	}
	function unlink(key: string) {
		if ($readonly) return;
		checkpoint();
		$edges = $edges.filter((e) => e.id !== key);
	}
	const samePort = (e: Edge, source: string, handle?: string | null) =>
		e.source === source && (e.sourceHandle ?? undefined) === (handle ?? undefined);
	function validConnection(c: { source: string; target: string; sourceHandle?: string | null }) {
		if (
			$readonly ||
			$edges.some((e) => samePort(e, c.source, c.sourceHandle) && e.target === c.target)
		)
			return false;
		// Only the last step of a loop may lead back, and only to its loop.
		const added = { ...c, id: 'new', sourceHandle: c.sourceHandle ?? undefined };
		const links = forward({ nodes: $nodes, edges: [...$edges, added] });
		return !links.some((e) => e.id === 'new') || !reach(links, c.target).has(c.source);
	}
	/** What arrived at a step in the last run, or what would arrive from the steps before it. */
	function sampleOf(key: string, events: Trace[], links: Edge[]) {
		const own = events.findLast((e) => e.nodeId === key)?.received;
		if (own) return own;
		const items = links.flatMap((link) => {
			const from = link.target === key && events.findLast((e) => e.nodeId === link.source);
			return from ? (from.result?.[link.sourceHandle ?? 'main'] ?? []) : [];
		});
		return items.length ? items : undefined;
	}
	/** The latest output of the steps before this one, by name. */
	function outputsOf(key: string, events: Trace[], links: Edge[]) {
		const before = reach(links, key, true);
		const found = new Map<string, unknown[]>();
		for (const e of events)
			if (e.nodeId && e.nodeId !== key && before.has(e.nodeId) && e.result) {
				const label = $nodes.find((n) => n.id === e.nodeId)?.data.label;
				if (label) found.set(label, itemsOf(e)!);
			}
		return found;
	}
	function pick(at?: Anchor) {
		if (busy || demo || hanoi) return;
		const output = $nodes.find((n) => n.data.kind === 'output');
		const last = $edges.find((e) => e.target === output?.id);
		const input = $nodes.find((n) => n.data.kind === 'input');
		anchor =
			at ??
			(last
				? { id: last.source, handle: last.sourceHandle, edge: last.id }
				: input && { id: input.id });
		picking = true;
		inspect = false;
		traceOpen = false;
		frozen = undefined;
		tick().then(() => {
			if (side) {
				side.scrollTop = 0;
				side.querySelector('input')?.focus({ preventScroll: true });
				if (window.innerWidth < 768) side.scrollIntoView();
			}
		});
	}
	function start(trigger: Partial<Step>) {
		const a = block({ kind: 'input', label: 'Tin nhắn đầu vào', ...trigger }, 0),
			b = block({ kind: 'output', label: 'Kết quả' }, 220);
		$nodes = [a, b];
		$edges = [link(a, b)];
		selected = a.id;
		if (trigger.schedule || trigger.webhook || trigger.mcp) detail = a.id;
		pick({ id: a.id });
	}
	function append(step: Step) {
		const at = anchor;
		const from = $nodes.find((n) => n.id === at?.id);
		const output = $nodes.find((n) => n.data.kind === 'output');
		if (!at || !from || !output) return toast.error('Chọn vị trí thêm node.');
		const edge = at.parallel
			? undefined
			: at.edge
				? $edges.find((e) => e.id === at.edge)
				: $edges.find((e) => samePort(e, from.id, at.handle));
		const steps = [step];
		if (step.kind === 'skill') {
			const beside = (key: string | undefined, back: boolean): boolean => {
				const node = $nodes.find((n) => n.id === key);
				if (node?.data.kind !== 'skill') return false;
				if (node.data.skill === step.skill) return true;
				const next = $edges.find((e) => (back ? e.target : e.source) === key);
				return beside(back ? next?.source : next?.target, back);
			};
			if (beside(from.id, true) || beside(edge?.target, false))
				return toast.error('AI này đã có kỹ năng đó.');
			const next = reach(forward({ nodes: $nodes, edges: $edges }), edge?.target ?? output.id);
			if (!$nodes.some((n) => next.has(n.id) && n.data.kind === 'ai' && !n.data.disabled))
				steps.push(ai());
		}
		checkpoint();
		let port = { from, handle: at.handle, edge };
		let first = '';
		for (const data of steps) {
			const item = place(data, port.from, port.edge, port.handle);
			first ||= item.id;
			port = {
				from: item,
				handle: portsOf(item.data)[0]?.id,
				edge: $edges.find((e) => samePort(e, item.id, portsOf(item.data)[0]?.id))
			};
		}
		selected = first;
		picking = false;
		inspect = false;
		if (side) side.scrollTop = 0;
		if (!['ai', 'skill'].includes(step.kind)) detail = first;
	}
	/** Adds a step after a port. It replaces `edge` when given, otherwise it leads to the result. */
	function place(data: Step, from: Block, edge?: Edge, handle?: string | null) {
		if (isCVSkill(data)) {
			remember = false;
			if (!input.trim() && !conversation.length) input = cvExample;
		}
		const label = unused(data.label, $nodes);
		const target = $nodes.find((n) => (edge ? n.id === edge.target : n.data.kind === 'output'))!;
		const ahead = forward({ nodes: $nodes, edges: $edges });
		// The edge that closes a loop leads left, to a step that must stay where it is.
		const back = !!edge && !ahead.some((e) => e.id === edge.id);
		const joined = back || ahead.filter((e) => e.target === target.id).length > 1;
		const item = block({ ...data, label }, from.position.x + COLUMN);
		const row = Math.max(
			0,
			portsOf(from.data).findIndex((p) => p.id === (handle ?? undefined))
		);
		item.position.y = edge && !joined ? target.position.y : from.position.y + row * ROW;
		const gap = item.position.x + COLUMN - target.position.x;
		if (gap > 0 && !back) {
			const later = reach(ahead, target.id);
			$nodes = $nodes.map((n) =>
				later.has(n.id) ? { ...n, position: { ...n.position, x: n.position.x + gap } } : n
			);
		}
		while (
			$nodes.some(
				(n) =>
					Math.abs(n.position.x - item.position.x) < 170 &&
					Math.abs(n.position.y - item.position.y) < 150
			)
		)
			item.position.y += ROW;
		$nodes = [...$nodes, item];
		$edges = [
			...$edges.map((e) => (e.id === edge?.id ? { ...e, target: item.id } : e)),
			...(edge ? [] : [link(from, item, handle)]),
			...(portsOf(item.data).length ? [link(item, target)] : []),
			// The first step dropped on this edge becomes the loop's body.
			...(item.data.kind === 'loop' ? [link(item, item, 'loop')] : [])
		];
		return item;
	}
	function addNote(data: Step = { kind: 'note', label: 'Ghi chú', value: '' }) {
		if ($readonly) return;
		checkpoint();
		const note = block({ ...data, label: unused(data.label, $nodes) }, 0);
		note.position = {
			x: Math.min(...$nodes.map((n) => n.position.x), 0),
			y: Math.min(...$nodes.map((n) => n.position.y), 100) - 170
		};
		$nodes = [...$nodes, note];
		selected = note.id;
	}
	function arrange() {
		if ($readonly) return;
		try {
			const next = tidy(snapshot());
			checkpoint();
			$nodes = next;
			revision++;
		} catch (e) {
			toast.error((e as Error).message);
		}
	}
	function choose(key: string) {
		picking = false;
		selected = key;
		inspect = true;
		traceOpen = false;
		if (side) side.scrollTop = 0;
	}
	function showPreview() {
		frozen = undefined;
		live = [];
		choose(view.path[0]?.id ?? '');
	}
	function inspectRun(turn: Turn) {
		if (!turn.workflow || busy) return;
		if (dirty && !confirm('Mở cấu hình của lượt chạy này? Thay đổi chưa lưu sẽ bị mất.')) return;
		open(turn.workflow);
		remember = !turn.privateRun;
		frozen = turn;
		live = turn.trace;
		input = turn.input;
		choose(turn.trace.find((e) => e.error)?.nodeId ?? ordered(turn.workflow)[0].id);
	}
	function exportFlow() {
		try {
			const data = serialize(snapshot());
			if (new Blob([JSON.stringify(redact(data), null, 2)]).size > 1048576)
				throw Error('Workflow vượt giới hạn 1 MB.');
			downloadJSON('workflow-' + id + '.json', data);
		} catch (e) {
			toast.error(String(e));
		}
	}
	async function upload(file?: File) {
		fileInput.value = '';
		if (!file || busy) return;
		fileError = '';
		try {
			if (file.size > 1048576) throw Error('Giới hạn tệp là 1 MB.');
			const f = parseWorkflow(await file.text(), block);
			if (dirty && !confirm('Mở bản sao từ tệp? Thay đổi chưa lưu sẽ bị mất.')) return;
			open(f);
			clean = '';
			if (f.nodes.some((n) => ['ai', 'http', 'mail', 'sendmail', 'mcp'].includes(n.data.kind)))
				toast.info('Tệp không mang theo khóa và công cụ. Chọn lại ở các bước cần dùng.');
			inspect = true;
			traceOpen = false;
			selected = f.nodes.find((n) => n.data.kind === 'input')!.id;
		} catch (e) {
			fileError = 'Không thể nhập. ' + String(e);
		}
	}

	import { hanoiId, question } from './hanoi';
	$: hanoi = template === hanoiId;
	import NodePicker from './NodePicker.svelte';
	import StepNode from './StepNode.svelte';
	import { onMount, setContext, tick } from 'svelte';
	import { writable } from 'svelte/store';
	import { SvelteFlow, MarkerType, Controls, Background, MiniMap, type Edge } from '@xyflow/svelte';
	import '@xyflow/svelte/dist/style.css';
	import { models, user, settings, showSidebar } from '$lib/stores';
	import { getAccessToken } from '$lib/stores/session';
	import { getSkills } from '$lib/apis/skills';
	import { updateUserSettings } from '$lib/apis/users';
	import { generateOpenAIChatCompletion } from '$lib/apis/openai';
	import History from './History.svelte';
	import {
		localModel,
		localSkill,
		type Turn,
		execute,
		type Workflow,
		type Block,
		type Step
	} from './workflow';
	import { toast } from 'svelte-sonner';
	import { v4 as uuid } from 'uuid';

	const nodes = writable<Block[]>([]),
		edges = writable<Edge[]>([]);
	let id = '',
		name = '',
		selected = '',
		input = '',
		busy = false;
	let skills: { id: string; name: string }[] = [];
	const cvExample = samplePrefix + '\n' + sampleProfile;
	import sampleProfile from './example.md?raw';
	import { isCVSkill, samplePrefix } from './resume';
	$: isCV = $nodes.some((n) => isCVSkill(n.data));
	$: missingSkill = $nodes.find(
		(n) =>
			n.data.kind === 'skill' &&
			!n.data.disabled &&
			n.data.skill &&
			![localSkill, 'hanoi-week', 'hanoi-trends'].includes(n.data.skill) &&
			!skills.some((s) => s.id === n.data.skill)
	);
	$: runBlocker = missingSkill
		? 'Chưa có kỹ năng ' + missingSkill.data.skill + '. Kiểm tra Skill Hub → Của tôi.'
		: unavailable
			? 'Model ' +
				unavailable.data.model +
				' không có trong danh sách. ' +
				(isCV ? 'Chọn model cho CV ở trên.' : 'Chọn lại trong Cấu hình.')
			: view.issue ||
				(!input.trim() && !lastInput && needsText
					? isCV
						? 'Nhập mô tả ứng viên hoặc dùng ví dụ để chạy thử.'
						: 'Nhập nội dung thử nghiệm để bật nút Chạy thử.'
					: '');
	$: trigger = $nodes.find((n) => n.data.kind === 'input');
	/** Whether a step reads the message itself. Flows that start with an API call can run without one. */
	$: needsText =
		demo ||
		hanoi ||
		(!trigger?.data.message &&
			$edges.some(
				(e) =>
					e.source === trigger?.id &&
					['ai', 'skill', 'output'].includes($nodes.find((n) => n.id === e.target)?.data.kind ?? '')
			));
	let history: Turn[] = [];
	let thread = uuid();
	let traceOpen = false;
	let chosen = '';
	$: threads = history.filter((t, i) => history.findIndex((x) => x.thread === t.thread) === i);
	let remember = true;
	let storageKey = '';
	let status = '';
	$: conversation = history.filter((t) => t.thread === thread && t.flowId === id);
	$: demo = template === 'demo-revenue';
	function resume(t: Turn) {
		const own = flows.find((f) => f.id === t.flowId);
		const f = (own && opened(own)) ?? t.workflow;
		if (!f) return toast.error('Agent chưa lưu hoặc đã bị xóa.');
		open(f);
		remember = !t.privateRun;
		thread = t.thread;
		input = '';
		traceOpen = true;
	}
	async function restore() {
		try {
			const legacy = localStorage.getItem(storageKey);
			history = await journal(storageKey, legacy ? redact(JSON.parse(legacy)) : 'read');
			if (legacy) localStorage.removeItem(storageKey);
		} catch {
			toast.error('Không đọc được lịch sử trên thiết bị.');
		} finally {
			loading = false;
		}
	}
	async function clearHistory() {
		if (!confirm('Xóa toàn bộ hội thoại và trace của tài khoản này trên trình duyệt?')) return;
		try {
			await journal(storageKey, 'clear');
			localStorage.removeItem(storageKey);
			history = [];
			chosen = '';
			thread = uuid();
			live = [];
			frozen = undefined;
		} catch {
			toast.error('Không xóa được dữ liệu trên thiết bị.');
		}
	}
	let tab = 'Agent của tôi';
	$: allowed = $user?.role === 'admin' || $user?.permissions?.workspace?.skills;
	let flows: SavedWorkflow[] = [];
	let loadError = '';
	$: saved = flows.find((f) => f.id === id);
	/** What decides whether the canvas differs from its saved copy. */
	const content = (flow: Omit<Workflow, 'id'>) =>
		JSON.stringify([
			flow.name,
			flow.settings?.errorWorkflow ?? '',
			flow.nodes.map(({ id, position, data }) => [id, position.x, position.y, data]),
			flow.edges.map((e) => [e.source, e.target, e.sourceHandle ?? ''])
		]);
	let clean = '';
	$: dirty = !!id && content(currentFlow($nodes, $edges, name, errorWorkflow)) !== clean;
	const opened = ({ id, name, data }: SavedWorkflow): Workflow => ({ id, name, ...data });
	async function loadFlows() {
		loadError = '';
		try {
			const token = getAccessToken();
			flows = await getWorkflows(token);
			// Workflows used to live in the account's settings. Each leaves there once the server has it.
			const old: Workflow[] = $settings.agentWorkflows ?? [];
			if (!old.length) return;
			const left: Workflow[] = [];
			for (const flow of old) {
				const builtIn = ['demo-revenue', hanoiId].includes(flow.id);
				const next = { ...flow, id: builtIn ? uuid() : flow.id, template: templateOf(flow) };
				if (flows.some((f) => f.id === next.id)) continue;
				try {
					const { nodes, edges, template } = next;
					const data = {
						nodes: nodes.map((n) => ({ ...n, data: upgrade(n.data) })),
						edges,
						template
					};
					flows = [...flows, await saveWorkflow(token, next.id, { name: next.name, data })];
				} catch {
					left.push(flow);
				}
			}
			await updateUserSettings(token, { ui: { agentWorkflows: left } });
			settings.set({ ...$settings, agentWorkflows: left });
			if (left.length) toast.error('Chưa chuyển được ' + left.length + ' Agent lên máy chủ.');
		} catch (e) {
			loadError = 'Không tải được danh sách Agent. ' + (e as Error).message;
		}
	}
	const loadCredentials = async () => {
		const credentials = await getCredentials(getAccessToken());
		resources.update((r) => ({ ...r, credentials }));
	};
	const loadTools = async () => {
		const tools = (await getTools(getAccessToken())) ?? [];
		resources.update((r) => ({ ...r, tools }));
	};
	$: index = $nodes.findIndex((n) => n.id === selected);
	onMount(() => {
		if (allowed && $user?.id) {
			storageKey = 'agent-history:v1:' + $user.id;
			void restore();
			void loadFlows();
			const token = getAccessToken();
			loadCredentials().catch(() => toast.error('Không tải được khóa truy cập.'));
			getWorkflowAccess(token)
				.then((access) => resources.update((r) => ({ ...r, access })))
				.catch(() => {});
			loadTools().catch(() => {});
		} else loading = false;
		if (allowed)
			getSkills(getAccessToken())
				.then(
					(list) => (skills = list.filter((s: { is_active?: boolean }) => s.is_active !== false))
				)
				.catch(() => toast.error('Không tải được kỹ năng.'));
	});
	function block(data: Step, x: number): Block {
		return {
			id: uuid(),
			type: data.kind === 'note' ? 'note' : 'step',
			position: { x, y: 100 },
			data
		};
	}
	function ai(prompt = ''): Step {
		return { kind: 'ai', label: 'AI Agent', model: $models?.[0]?.id, prompt };
	}
	function link(a: Block, b: Block, handle?: string | null): Edge {
		return {
			id: uuid(),
			source: a.id,
			target: b.id,
			sourceHandle: handle ?? portsOf(a.data)[0]?.id
		};
	}
	function open(flow?: Workflow) {
		picking = false;
		const a = block({ kind: 'input', label: 'Đầu vào' }, 0),
			b = block(ai(), 220),
			c = block({ kind: 'output', label: 'Kết quả' }, 440);
		template = flow ? templateOf(flow) : 'custom';
		inspect = false;
		live = [];
		frozen = undefined;
		fileError = '';
		id = flow?.id ?? uuid();
		name = flow?.name ?? 'Agent mới';
		errorWorkflow = flow?.settings?.errorWorkflow ?? '';
		// Older saved flows carry the previous node type and inline style.
		$nodes = flow
			? structuredClone(flow.nodes).map(({ id, position, data }) => ({
					id,
					type: data.kind === 'note' ? 'note' : 'step',
					position,
					data: upgrade(data)
				}))
			: [a, b, c];
		past = [];
		future = [];
		detail = '';
		lastInput = '';
		const cv = $nodes.some((n) => isCVSkill(n.data));
		if (cv) remember = false;
		$edges = flow ? structuredClone(flow.edges) : [link(a, b), link(b, c)];
		selected = $nodes.find((n) => n.data.kind === 'ai')?.id ?? '';
		input = cv
			? cvExample
			: template === hanoiId
				? question
				: template === 'demo-revenue'
					? 'Doanh thu tháng 5 tăng bao nhiêu?'
					: '';
		thread = uuid();
		traceOpen = template === 'demo-revenue' || template === hanoiId;
		status = '';
		const own = flows.find((f) => f.id === id);
		clean = content(
			own ? { ...own.data, name: own.name } : currentFlow($nodes, $edges, name, errorWorkflow)
		);
	}
	function insert(data: Step, destination?: Block) {
		const target =
			destination ??
			(data.kind === 'skill'
				? ($nodes.find((n) => n.id === selected && n.data.kind === 'ai') ??
					$nodes.find((n) => n.data.kind === 'ai'))
				: $nodes.find((n) => n.data.kind === 'output'));
		const edge = $edges.find((e) => e.target === target?.id);
		const from = $nodes.find((n) => n.id === edge?.source);
		if (!edge || !from) return toast.error('Thêm bước AI trước khi chọn kỹ năng.');
		live = [];
		selected = place(data, from, edge).id;
	}
	function remove(key: string) {
		if (!middle(key) || busy || demo) return;
		checkpoint();
		const node = $nodes.find((n) => n.id === key)!;
		const ahead = new Set(forward({ nodes: $nodes, edges: $edges }).map((e) => e.id));
		const out = $edges.filter((e) => e.source === key && e.target !== key);
		const after = out.find((e) => samePort(e, key, portsOf(node.data)[0]?.id)) ?? out[0];
		// Without its loop, the body runs once between the steps around it.
		const body = out.find((e) => node.data.kind === 'loop' && e.sourceHandle === 'loop');
		const kept = $edges.filter((e) => e.target !== key && e.source !== key);
		for (const e of $edges.filter((e) => e.target === key && e.source !== key)) {
			const target = (body && ahead.has(e.id) ? body : after)?.target;
			if (target && !kept.some((k) => samePort(k, e.source, e.sourceHandle) && k.target === target))
				kept.push({ ...e, target });
		}
		$edges = kept;
		$nodes = $nodes.filter((n) => n.id !== key);
		if (selected === key) selected = '';
	}
	let errorWorkflow = '';
	const currentFlow = (
		nodes: Block[],
		edges: Edge[],
		name: string,
		errorWorkflow: string
	): Workflow => ({
		id,
		name: name.trim(),
		template,
		nodes: nodes.map(({ id, type, position, data }) => ({ id, type, position, data: { ...data } })),
		edges: edges.map(({ id, source, target, sourceHandle }) => ({
			id,
			source,
			target,
			...(sourceHandle && { sourceHandle })
		})),
		...(errorWorkflow && { settings: { errorWorkflow } })
	});
	const snapshot = () => currentFlow($nodes, $edges, name, errorWorkflow);
	const dataOf = ({ nodes, edges, template, settings }: Workflow) => ({
		nodes,
		edges,
		template,
		settings: settings ?? {}
	});
	/** Changes a saved workflow and takes over the server's copy. Returns whether it worked. */
	async function change(action: () => Promise<SavedWorkflow>, done = '') {
		if (busy) return false;
		busy = true;
		try {
			const flow = await action();
			flows = flows.some((f) => f.id === flow.id)
				? flows.map((f) => (f.id === flow.id ? flow : f))
				: [flow, ...flows];
			if (done) toast.success(done);
			return true;
		} catch (e) {
			toast.error((e as Error).message);
			return false;
		} finally {
			busy = false;
		}
	}
	async function saveFlow() {
		const flow = snapshot();
		const form = { name: flow.name, data: dataOf(prepare(flow)) };
		if (!(await change(() => saveWorkflow(getAccessToken(), id, form), 'Đã lưu thay đổi')))
			return false;
		clean = content(flow);
		return true;
	}
	async function setActive(flow: SavedWorkflow | undefined, active: boolean) {
		if (flow?.id === id || !flow) {
			if (active && (dirty || !flow) && !(await saveFlow())) return;
		}
		await change(
			() => setWorkflowActive(getAccessToken(), flow?.id ?? id, active),
			active ? 'Đã bật. Lịch, webhook và MCP bắt đầu hoạt động.' : 'Đã tắt lịch, webhook và MCP.'
		);
		// The switch follows the server's answer, also when it refused.
		flows = flows;
	}
	async function deleteFlow(flow: SavedWorkflow) {
		if (busy || !confirm('Xóa ' + flow.name + ' cùng lịch, webhook và lượt chạy của nó?')) return;
		busy = true;
		try {
			await deleteWorkflow(getAccessToken(), flow.id);
			flows = flows.filter((f) => f.id !== flow.id);
			toast.success('Đã xóa ' + flow.name);
		} catch (e) {
			toast.error((e as Error).message);
		} finally {
			busy = false;
		}
	}
	const automatic = (flow: SavedWorkflow) => {
		const step = flow.data.nodes.find((n) => n.data.kind === 'input')?.data;
		return flow.is_active || !!step?.schedule || !!step?.webhook || !!step?.mcp;
	};
	const describe = (flow: SavedWorkflow) =>
		flow.data.nodes.filter((n) => n.data.kind !== 'note').length +
		' bước' +
		(!automatic(flow)
			? ''
			: !flow.is_active
				? ' · Đang tắt'
				: flow.next_run_at
					? ' · Chạy lúc ' + new Date(flow.next_run_at / 1e6).toLocaleString('vi-VN')
					: ' · Đang bật');
	function showRun(run: WorkflowRun) {
		frozen = undefined;
		live = run.trace ?? [];
		const event = live.find((e) => e.error) ?? live.at(-1);
		selected = event?.nodeId ?? '';
	}
	const webhookSample = JSON.stringify(
		{ method: 'POST', headers: {}, query: {}, body: { name: 'An', total: 12 } },
		null,
		2
	);
	let lastInput = '';
	let controller: AbortController | undefined;
	/** Runs the flow, or with `until` only the steps that one needs. Partial runs are not saved. */
	async function run(until = '') {
		if (busy) return;
		const text = input.trim() || lastInput || trigger?.data.message || '';
		if (until) {
			notice = '';
			try {
				plan(snapshot(), until);
			} catch (e) {
				// A toast would sit behind the open node window.
				if (detail) notice = String(e);
				else toast.error(String(e));
				return;
			}
		} else if (runBlocker) return toast.error(runBlocker);
		lastInput = text;
		picking = false;
		const turn: Turn = {
			privateRun: !remember,
			workflow: structuredClone(snapshot()),
			id: uuid(),
			flowId: id,
			thread,
			name,
			start: Date.now(),
			ms: 0,
			input: text,
			answer: '',
			trace: []
		};
		busy = true;
		live = [];
		frozen = undefined;
		if (!until) {
			inspect = true;
			traceOpen = false;
			input = '';
		}
		controller = new AbortController();
		const before = selected;
		status = 'Đang chạy…';
		try {
			const report = (event: Trace) => {
				const at = turn.trace.findIndex((t) => t.sequence === event.sequence);
				if (at < 0) turn.trace.push(event);
				else turn.trace[at] = event;
				live = [...turn.trace];
				if (event.status !== 'running') return;
				if (!until) selected = event.nodeId ?? '';
				status = 'Đang chạy · ' + event.label;
			};
			const previous = [...conversation].reverse();
			turn.answer =
				demo || hanoi
					? await execute(
							turn.workflow!,
							turn.input,
							async (body) => {
								const response = await generateOpenAIChatCompletion(getAccessToken(), body);
								const message = response?.choices?.[0]?.message;
								return { response, content: message?.content, tool_calls: message?.tool_calls };
							},
							report,
							previous,
							report,
							controller.signal
						)
					: await runWorkflow(
							getAccessToken(),
							{
								workflow: dataOf(prepare(turn.workflow!)),
								item: turn.input,
								messages: historyOf(previous, turn.input),
								until: until || undefined
							},
							report,
							controller.signal
						);
		} catch (e) {
			turn.error = controller.signal.aborted ? 'Đã dừng lượt chạy.' : (e as Error).message;
			for (const event of turn.trace)
				if (event.status === 'running')
					Object.assign(event, { status: 'error', error: turn.error });
			live = [...turn.trace];
		} finally {
			turn.end = Date.now();
			turn.ms = turn.end - turn.start;
			turn.status = turn.error ? 'error' : 'success';
			busy = false;
			status = '';
			controller = undefined;
			if (until) {
				if (turn.error && !detail) toast.error(turn.error);
				if (!detail) choose(until);
			} else {
				const saved = redact(turn);
				history = [saved, ...history].slice(0, 40);
				if (!turn.privateRun && storageKey)
					try {
						await journal(storageKey, [saved]);
					} catch {
						toast.error('Chưa lưu được. Hãy tải trace JSON trước khi đóng trang.');
					}
				selected = before;
				inspect = false;
				traceOpen = true;
				if (side) side.scrollTop = 0;
			}
		}
	}
</script>

<svelte:window
	on:keydown={keydown}
	on:beforeunload={(e) => {
		if (dirty) e.preventDefault();
	}}
/>

<section class="aw flex h-full min-w-0 flex-1 flex-col text-sm dark:bg-base-900">
	{#if !allowed}<p>Bạn cần quyền sử dụng Skill Hub.</p>
	{:else}
		<input
			type="file"
			hidden
			accept=".json,application/json"
			bind:this={fileInput}
			on:change={() => upload(fileInput.files?.[0])}
		/>
		{#if fileError}<p role="alert" class="p-2 text-red-500">{fileError}</p>{/if}
		{#if loading}<p>Đang tải lịch sử…</p>{:else if !id}
			<div class="mx-auto w-full max-w-5xl overflow-auto p-5 md:p-10">
				<header class="flex-wrap">
					{#if !$showSidebar}<button
							on:click={() => showSidebar.set(true)}
							aria-label="Mở thanh bên">☰</button
						>{/if}
					<h1 class="flex-1 text-2xl font-semibold">Agent Workspace</h1>
					<button on:click={() => (connecting = true)}>Kết nối MCP</button>
					<button on:click={() => (managingKeys = true)}>Khóa truy cập</button>
					<button on:click={() => fileInput.click()}>↑ Tải lên JSON</button>
					<button
						class="primary"
						on:click={() => {
							open();
							$nodes = [];
							$edges = [];
							selected = '';
							clean = content(snapshot());
							pick();
						}}>＋ Tạo Agent</button
					>
				</header>
				<nav class="my-6 flex gap-2 border-b dark:border-base-700">
					{#each ['Agent của tôi', 'Lịch sử hội thoại'] as t}
						<button class:active={tab === t} on:click={() => (tab = t)}>{t}</button>
					{/each}
				</nav>
				{#if tab === 'Lịch sử hội thoại'}
					<div class="mb-4 flex items-center justify-between">
						<small>40 lượt gần nhất trên trình duyệt này · Mới nhất trước</small
						>{#if history.length}<button
								on:click={() => downloadJSON('agent-history.json', [...history].reverse())}
								>↓ Tải tất cả trace</button
							>{/if}<button on:click={clearHistory}>Xóa lịch sử</button>
					</div>
					{#if chosen}
						<button class="mb-3" on:click={() => (chosen = '')}>← Tất cả hội thoại</button>
						<History {inspectRun} turns={history.filter((t) => t.thread === chosen)} {resume} />
					{:else}
						{#each threads as t}
							<article class="mb-3">
								<button class="w-full text-left" on:click={() => (chosen = t.thread)}
									><strong
										>{t.name} · {history.filter((x) => x.thread === t.thread).length} lượt</strong
									>
									<p class="truncate">{t.input}</p>
									<small
										>{new Date(t.start).toLocaleString('vi-VN')} · Xem hội thoại và trace →</small
									></button
								>
							</article>
						{:else}Chưa có hội thoại.{/each}
					{/if}
				{:else}
					{#if loadError}<p role="alert" class="mb-3 text-red-500">
							{loadError} <button on:click={loadFlows}>Thử lại</button>
						</p>{/if}
					{#if !flows.length && !loadError}<p class="mb-5 text-base-500">
							Chưa có Agent. Nhấn “Tạo Agent” để dựng luồng đầu tiên.
						</p>{/if}
					<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
						{#each flows as f (f.id)}
							<article>
								<button class="w-full text-left" on:click={() => open(opened(f))}
									><strong>{f.name}</strong>
									<p>{describe(f)}</p></button
								>
								<div class="mt-2 flex items-center justify-between pl-3">
									{#if automatic(f)}<Switch
											state={f.is_active}
											disabled={busy}
											ariaLabel={'Bật lịch, webhook và MCP của ' + f.name}
											on:change={(e) => setActive(f, e.detail)}
										/>{:else}<span></span>{/if}
									<button disabled={busy} class="text-red-500" on:click={() => deleteFlow(f)}
										>Xóa</button
									>
								</div>
							</article>
						{/each}
					</div>{/if}
			</div>
		{:else}
			<header class="flex-wrap p-3">
				<button
					disabled={busy}
					on:click={() => {
						if (!dirty || confirm('Về danh sách? Các thay đổi chưa lưu sẽ bị mất.')) id = '';
					}}>← Danh sách</button
				>
				{#if !demo && !hanoi}<button class="primary" disabled={busy} on:click={() => pick()}
						>＋ Thêm node</button
					>{/if}
				<button disabled={busy || !$nodes.length} class:active={inspect} on:click={showPreview}
					>Xem trước</button
				>
				<button
					disabled={busy || !$nodes.length}
					class:active={!picking && !inspect && !traceOpen}
					on:click={() => {
						picking = false;
						inspect = false;
						traceOpen = false;
					}}>Cấu hình</button
				>
				<button
					disabled={busy || !$nodes.length}
					class:active={traceOpen}
					on:click={() => {
						picking = false;
						inspect = false;
						traceOpen = true;
					}}>Hội thoại & trace</button
				>
				<button disabled={busy} on:click={() => fileInput.click()}>↑ Tải lên JSON</button>
				<button disabled={busy || !$nodes.length || !name.trim()} on:click={exportFlow}
					>↓ Tải luồng</button
				>
				<input
					disabled={busy}
					aria-label="Tên Agent"
					class="min-w-24 flex-1 font-semibold"
					bind:value={name}
				/>
				{#if !demo && !hanoi && (trigger?.data.schedule || trigger?.data.webhook || trigger?.data.mcp || saved?.is_active)}
					<span class="flex items-center gap-2 text-xs"
						>{saved?.is_active ? 'Đang bật' : 'Đang tắt'}
						<Switch
							state={!!saved?.is_active}
							disabled={busy}
							ariaLabel="Bật lịch, webhook và MCP"
							on:change={(e) => setActive(saved, e.detail)}
						/></span
					>
				{/if}
				<button
					class="primary"
					disabled={busy || !$nodes.length || !name.trim() || (!!saved && !dirty)}
					on:click={saveFlow}>{saved && !dirty ? 'Đã lưu' : 'Lưu'}</button
				>
			</header>
			<div class="flex min-h-0 flex-1 flex-col overflow-auto md:flex-row">
				<div class="relative min-w-0 min-h-80 flex-1 bg-base-50 dark:bg-base-950">
					{#if !$nodes.length}
						<div class="starter">
							<button on:click={() => pick()}><b>＋</b>Thêm bước đầu tiên</button><button
								on:click={() => {
									open();
									pick({ id: $nodes[0].id });
								}}><b>AI</b>Tạo nhanh Agent</button
							>
						</div>
					{/if}
					{#key id + ':' + $nodes.length + ':' + revision}
						<SvelteFlow
							{nodeTypes}
							{edgeTypes}
							defaultEdgeOptions={{ markerEnd: { type: MarkerType.ArrowClosed } }}
							zoomOnDoubleClick={false}
							maxZoom={1.5}
							{nodes}
							nodesConnectable={!hanoi && !demo && !busy}
							nodesDraggable={!busy}
							{edges}
							fitView
							fitViewOptions={{ padding: 0.25 }}
							deleteKey={null}
							on:nodeclick={(e) => choose(e.detail.node.id)}
							on:nodedragstart={checkpoint}
							isValidConnection={validConnection}
							onedgecreate={(connection) => {
								checkpoint();
								return connection;
							}}
							onconnectend={(_, state) => {
								if (state.toNode || !state.fromNode || state.fromHandle?.type !== 'source') return;
								pick({ id: state.fromNode.id, handle: state.fromHandle.id, parallel: true });
							}}
						>
							<Background /><Controls />
							{#if $nodes.length > 6}<MiniMap
									width={150}
									height={100}
									pannable
									zoomable
									nodeColor={(n) => (n.type === 'note' ? '#d9b64a' : '#8363e6')}
								/>{/if}
						</SvelteFlow>
					{/key}
					{#if $nodes.length}
						{#if !demo && !hanoi}
							<div class="undo">
								<button
									title="Hoàn tác (Ctrl+Z)"
									aria-label="Hoàn tác"
									disabled={busy || !past.length}
									on:click={undo}>↶</button
								><button
									title="Làm lại (Ctrl+Shift+Z)"
									aria-label="Làm lại"
									disabled={busy || !future.length}
									on:click={redo}>↷</button
								><button title="Sắp xếp sơ đồ" disabled={busy} on:click={arrange}>Sắp xếp</button
								><button title="Thêm ghi chú" disabled={busy} on:click={() => addNote()}
									>Ghi chú</button
								>
							</div>
						{/if}
						<div class="execute">
							{#if busy}<button class="stop" on:click={() => controller?.abort()}>■ Dừng</button>
							{:else}<button
									class="primary"
									disabled={!!runBlocker}
									title={runBlocker || 'Ctrl+Enter'}
									on:click={() => run()}>▶ Chạy luồng</button
								>{/if}
						</div>
					{/if}
				</div>
				<aside
					class="flex w-full shrink-0 flex-col gap-3 overflow-y-auto p-4"
					bind:this={side}
					class:wide={traceOpen || inspect}
				>
					{#if picking}
						{#key anchor}<NodePicker
								first={!$nodes.length}
								anchor={$nodes.find((n) => n.id === anchor?.id)?.data.label ?? 'đầu vào'}
								{skills}
								models={$models ?? []}
								{start}
								close={() => (picking = false)}
								add={append}
							/>{/key}
					{:else}
						{#if inspect}
							{#if frozen}<small>Ảnh chụp lượt {frozen.id}</small>{/if}
							<Inspector
								path={view.path}
								issue={view.issue}
								{selected}
								{choose}
								trace={live}
								{input}
							/>
							{#if !busy}<button
									class="active"
									on:click={() => {
										picking = false;
										inspect = false;
										traceOpen = false;
									}}>Chỉnh cấu hình</button
								>{/if}
						{:else if !busy}
							{#if hanoi}
								<small
									>Open-Meteo · 7 ngày đã kết thúc. Model chọn hai nhận định từ số liệu đã tính.</small
								>
								{#each $nodes as node, i}{#if node.data.kind === 'ai'}<select
											aria-label="Model báo cáo"
											bind:value={$nodes[i].data.model}
											><option value={undefined}>Chọn model</option
											>{#each $models ?? [] as m}<option value={m.id}>{m.name || m.id}</option
												>{/each}</select
										>{/if}{/each}
							{/if}
							{#if !traceOpen}
								{#if !demo && !hanoi}
									<button class="active" on:click={() => pick()}>＋ Thêm node cuối luồng</button>
									<small
										>Nhấn + để chèn node, nhấp đúp node để mở chi tiết. Kéo từ cổng ra vùng trống để
										tạo nhánh song song. Phím tắt: N thêm, D tắt hoặc bật, Ctrl+D nhân bản, Delete
										xóa, Ctrl+Enter chạy.</small
									>
								{:else if hanoi}
									<strong>Thêm bước</strong>
									<small
										>Có thể thêm data-analysis-reporting hoặc visualization-selection từ Skill Hub.
										Model nhận hướng dẫn của skill. Ứng dụng tạo tệp tại trình duyệt.</small
									>
									<select
										aria-label="Thêm kỹ năng"
										on:change={(e) => {
											const s = skills.find((x) => x.id === e.currentTarget.value);
											if (s && !$nodes.some((n) => n.data.skill === s.id))
												insert({ kind: 'skill', label: s.name, skill: s.id });
											e.currentTarget.value = '';
										}}
									>
										<option value="">＋ Kỹ năng đã nhập ({skills.length})</option>
										{#each skills as s}<option value={s.id}>{s.name}</option>{/each}</select
									>
									<small>Chọn bước AI trước khi thêm kỹ năng.</small>
								{/if}
								{#if index >= 0}
									<strong>{$nodes[index].data.label}</strong>
									{#if !hanoi && !demo}
										{#key [selected, revision, detail].join()}<NodeForm
												data={$nodes[index].data}
												change={(patch) => update(selected, patch)}
												sample={sampleOf(selected, live, $edges)}
												outputs={outputsOf(selected, live, $edges)}
												hideModel={isCV}
											/>{/key}
									{:else if demo && $nodes[index].data.kind === 'ai'}
										<select aria-label="Model" bind:value={$nodes[index].data.model}>
											<option value={undefined}>Chọn model</option>
											<option value={localModel}>Mẫu cục bộ · Không gọi AI</option>
											{#each $models ?? [] as m}<option value={m.id}>{m.name || m.id}</option
												>{/each}</select
										>
										<textarea
											disabled={$nodes[index].data.model === localModel}
											rows="3"
											placeholder="Chỉ dẫn cho AI"
											bind:value={$nodes[index].data.prompt}
										></textarea>
									{/if}
									{#if !demo && (hanoi ? $nodes[index].data.kind === 'skill' && !['hanoi-week', 'hanoi-trends'].includes($nodes[index].data.skill ?? '') : middle(selected))}<button
											class="text-red-500"
											on:click={() => remove(selected)}>Xóa bước</button
										>{/if}
								{/if}
								{#if !demo && !hanoi && (index < 0 || $nodes[index].data.kind === 'input')}
									<label class="grid gap-1 text-xs"
										>Khi luồng tự động bị lỗi, chạy
										<select bind:value={errorWorkflow}>
											<option value="">Không chạy gì</option>
											{#each $resources.flows as f (f.id)}<option value={f.id}>{f.name}</option
												>{/each}
										</select></label
									>
									<small
										>Luồng được chọn nhận {'{{ $json.workflow.name }}'} và {'{{ $json.run.error }}'}.</small
									>
								{/if}
							{/if}
							{#if demo}<small
									>Dữ liệu mẫu tháng 2–6 · {$nodes.find((n) => n.data.kind === 'ai')?.data.model ===
									localModel
										? 'Mẫu cục bộ, không gọi AI.'
										: 'Gửi nội dung đến model đã chọn.'}</small
								>{/if}
						{/if}
						<header>
							<strong class="flex-1">Hội thoại</strong><button
								disabled={busy}
								on:click={() => {
									thread = uuid();
									live = [];
									lastInput = '';
									frozen = undefined;
									input = hanoi ? question : isCV ? cvExample : '';
								}}>＋ Cuộc mới</button
							>
						</header>
						{#if demo}<button
								class="active"
								disabled={busy}
								on:click={() =>
									(input = conversation.length
										? 'Còn tháng trước?'
										: 'Doanh thu tháng 5 tăng bao nhiêu?')}
								>{conversation.length
									? 'Còn tháng trước?'
									: 'Doanh thu tháng 5 tăng bao nhiêu?'}</button
							>{/if}
						{#if isCV}
							{#each $nodes as node, i}
								{#if node.data.kind === 'ai'}
									<label
										>Model cho CV · {node.data.label}
										<select class="mt-1 w-full" disabled={busy} bind:value={$nodes[i].data.model}>
											<option value={undefined}>Chọn model</option>
											{#if node.data.model && !$models?.some((m) => m.id === node.data.model)}<option
													disabled
													value={node.data.model}>{node.data.model} (không khả dụng)</option
												>{/if}
											{#each $models ?? [] as m}<option value={m.id}>{m.name || m.id}</option
												>{/each}
										</select></label
									>
								{/if}
							{/each}
							{#if input === cvExample}<small
									>Hồ sơ minh họa có số liệu giả lập. Thay toàn bộ bằng thông tin của bạn trước khi
									ứng tuyển.</small
								>
								<button disabled={busy} on:click={() => (input = '')}>Nhập hồ sơ của tôi</button>
							{:else if !input.trim() && !conversation.length}<button
									class="active"
									disabled={busy}
									on:click={() => (input = cvExample)}>Dùng ví dụ CV</button
								>{/if}
						{/if}
						{#if trigger?.data.webhook && !input.trim()}<button
								class="active"
								disabled={busy}
								on:click={() => (input = webhookSample)}>Dùng mẫu yêu cầu webhook</button
							>{/if}
						{#if trigger?.data.mcp?.fields && !input.trim()}<button
								class="active"
								disabled={busy}
								on:click={() => (input = mcpSample(trigger.data.mcp?.fields ?? []))}
								>Dùng mẫu đầu vào MCP</button
							>{/if}
						<textarea
							disabled={busy}
							rows={isCV || input.startsWith('{') ? 7 : 2}
							placeholder="Nhập nội dung thử nghiệm"
							bind:value={input}
						></textarea>
						<label class="text-xs"
							><input
								type="checkbox"
								disabled={busy || conversation.length > 0}
								bind:checked={remember}
							/> Lưu hội thoại và trace trên trình duyệt này (chọn trước lượt đầu)</label
						>
						<small
							>{hanoi
								? 'Mỗi lượt lấy dữ liệu mới và gửi riêng đến model.'
								: 'Model nhận tối đa 5 lượt trước.'} Tránh nhập thông tin bí mật.</small
						>
						<button
							class="primary"
							disabled={busy || !!runBlocker}
							title={runBlocker || undefined}
							on:click={() => run()}
							>{busy
								? 'Đang chạy…'
								: !input.trim() && lastInput
									? '↻ Chạy lại'
									: '▶ Chạy thử'}</button
						>
						{#if !busy && runBlocker}<small
								role="status"
								class:text-red-500={!!missingSkill || !!unavailable || !!view.issue}
								>{runBlocker}</small
							>{/if}
						{#if status}<small aria-live="polite">{status}</small>{/if}
						{#if traceOpen}
							<History {inspectRun} turns={conversation} />
							{#if saved && !demo && !hanoi}{#key id}<Runs {id} show={showRun} />{/key}{/if}
						{/if}
					{/if}
				</aside>
			</div>
			{#if detailNode}
				{#key detail}<NodeDetail
						data={detailNode.data}
						events={live.filter((e) => e.nodeId === detail)}
						sample={sampleOf(detail, live, $edges)}
						outputs={outputsOf(detail, live, $edges)}
						hideModel={isCV}
						{busy}
						{notice}
						change={(patch) => update(detail, patch)}
						run={() => run(detail)}
						stop={() => controller?.abort()}
						close={() => (detail = '')}
					/>{/key}
			{/if}
		{/if}
		{#if managingKeys}<Credentials
				credentials={$resources.credentials}
				changed={loadCredentials}
				close={() => (managingKeys = false)}
			/>{/if}
		{#if connecting}<McpConnection close={() => (connecting = false)} />{/if}
		{#if addingServer}<McpServer added={loadTools} close={() => (addingServer = false)} />{/if}
	{/if}
</section>

<style>
	.starter {
		position: absolute;
		inset: 0;
		display: flex;
		align-items: center;
		justify-content: center;
		gap: 16px;
		z-index: 5;
		pointer-events: none;
	}
	.starter button {
		pointer-events: auto;
		font-weight: 600;
	}
	.starter b {
		display: grid;
		place-items: center;
		margin: 0 auto 12px;
		width: 84px;
		height: 84px;
		border: 2px dashed #9488c9;
		border-radius: 18px;
		font-size: 30px;
		color: #8564de;
		background: #9880ff0a;
	}
	:global(.dark) .aw :global(.svelte-flow) {
		--xy-minimap-background-color-default: #1d1e26;
		--xy-minimap-mask-background-color-default: #0b0b14aa;
		--xy-attribution-background-color-default: transparent;
	}
	@media (max-width: 767px) {
		.aw :global(.svelte-flow__minimap) {
			display: none;
		}
	}
	:global(.dark) .aw :global(.svelte-flow__controls-button) {
		background: #25262f;
		border-color: #62657a;
		color: #ececf4;
	}
	.undo,
	.execute {
		position: absolute;
		z-index: 5;
		top: 10px;
		left: 10px;
	}
	.execute {
		top: auto;
		bottom: 18px;
		left: 50%;
		transform: translateX(-50%);
	}
	.execute button {
		font-weight: 600;
		padding: 10px 18px;
		box-shadow: 0 4px 14px #1e1b4b33;
	}
	.stop {
		background: #c93a3a;
		color: white;
	}
	.stop:hover {
		background: #a82d2d;
	}

	aside {
		border-inline-start: 1px solid #8883;
	}
	aside > * {
		flex-shrink: 0;
	}
	@media (max-width: 767px) {
		aside {
			overflow: visible !important;
		}
	}

	@media (min-width: 768px) {
		aside {
			width: 300px;
		}
		aside.wide {
			width: min(44%, 510px);
		}
	}
	aside :global(article) {
		min-width: 0;
	}

	header {
		display: flex;
		gap: 10px;
		align-items: center;
	}
	button,
	input,
	select,
	textarea {
		padding: 8px 12px;
		border-radius: 10px;
	}
	select,
	textarea,
	article {
		border: 1px solid #8883;
	}
	article {
		padding: 12px;
		border-radius: 16px;
	}
	button:hover,
	.active {
		background: #8882;
	}
	button:disabled {
		opacity: 0.45;
	}
	.primary {
		background: #6546ce;
		color: white;
	}
	.primary:hover {
		background: #5336b3;
	}
	small,
	article p {
		opacity: 0.7;
		line-height: 1.6;
	}
	.aw :global(.svelte-flow__handle) {
		width: 10px;
		height: 10px;
	}
</style>
