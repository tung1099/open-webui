<script lang="ts">
	import { onMount } from 'svelte';
	import { writable } from 'svelte/store';
	import { SvelteFlow, Position, Controls, Background, type Edge } from '@xyflow/svelte';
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
	let history: Turn[] = [];
	let thread = uuid();
	let traceOpen = false;
	let chosen = '';
	$: threads = history.filter((t, i) => history.findIndex((x) => x.thread === t.thread) === i);
	let remember = true;
	let storageKey = '';
	let status = '';
	$: conversation = history.filter((t) => t.thread === thread && t.flowId === id);
	$: demo = id === 'demo-revenue';
	function demoFlow() {
		const steps: Step[] = [
			{ kind: 'input', label: 'Câu hỏi' },
			{ kind: 'tool', label: 'Tra cứu doanh thu' },
			{ kind: 'skill', label: 'Tính tăng trưởng', skill: localSkill },
			{
				kind: 'ai',
				label: 'Viết báo cáo',
				model: localModel,
				prompt:
					'Báo cáo doanh thu theo tháng, so sánh với tháng trước bằng số tiền và phần trăm. Chỉ dùng dữ liệu mẫu được cung cấp.'
			},
			{ kind: 'output', label: 'Trả lời' }
		];
		const list = steps.map((step, i) => block(step, i * 200));
		return {
			id: 'demo-revenue',
			name: 'Demo · Doanh thu',
			nodes: list,
			edges: list.slice(1).map((n, i) => link(list[i], n))
		};
	}
	function resume(t: Turn) {
		const f =
			flows.find((f) => f.id === t.flowId) ??
			(t.flowId === 'demo-revenue' ? demoFlow() : undefined);
		if (!f) return toast.error('Agent chưa lưu hoặc đã bị xóa.');
		open(f);
		remember = !t.privateRun;
		thread = t.thread;
		input = '';
		traceOpen = true;
	}
	function persist() {
		if (!storageKey || !remember) return;
		try {
			localStorage.setItem(storageKey, JSON.stringify(history.filter((t) => !t.privateRun)));
		} catch {
			toast.error('Không thể lưu lịch sử vào trình duyệt.');
		}
	}
	function clearHistory() {
		if (!confirm('Xóa toàn bộ hội thoại và trace của tài khoản này trên trình duyệt?')) return;
		history = [];
		chosen = '';
		thread = uuid();
		try {
			if (storageKey) localStorage.removeItem(storageKey);
		} catch {
			toast.error('Không xóa được dữ liệu trên thiết bị.');
		}
	}
	let tab = 'Agent của tôi';
	const templates = ['Tóm tắt tài liệu', 'Soạn email', 'Phân tích báo cáo'];
	$: allowed = $user?.role === 'admin' || $user?.permissions?.workspace?.skills;
	$: flows = $settings.agentWorkflows ?? [];
	$: index = $nodes.findIndex((n) => n.id === selected);
	onMount(() => {
		if (allowed && $user?.id) {
			storageKey = 'agent-history:v1:' + $user.id;
			try {
				history = JSON.parse(localStorage.getItem(storageKey) ?? '[]');
			} catch {
				toast.error('Không đọc được lịch sử.');
			}
		}
		if (allowed)
			getSkills(getAccessToken())
				.then(
					(list) => (skills = list.filter((s: { is_active?: boolean }) => s.is_active !== false))
				)
				.catch(() => toast.error('Không tải được kỹ năng.'));
	});
	function block(data: Step, x: number): Block {
		const color = {
			tool: '#0d9488',
			input: '#059669',
			ai: '#7c3aed',
			skill: '#d97706',
			output: '#0284c7'
		}[data.kind];
		return {
			id: uuid(),
			sourcePosition: Position.Right,
			targetPosition: Position.Left,
			type: data.kind === 'input' || data.kind === 'output' ? data.kind : 'default',
			position: { x, y: 100 },
			data,
			style:
				'border:1px solid ' +
				color +
				';border-top-width:4px;border-radius:12px;padding:17px 8px;font-weight:600;'
		};
	}
	function ai(prompt = ''): Step {
		return { kind: 'ai', label: 'AI Agent', model: $models?.[0]?.id, prompt };
	}
	function link(a: Block, b: Block): Edge {
		return { id: uuid(), source: a.id, target: b.id };
	}
	function open(flow?: Workflow, title = '') {
		const a = block({ kind: 'input', label: 'Đầu vào' }, 0),
			b = block(ai(title ? title + ' dựa trên nội dung được cung cấp.' : ''), 220),
			c = block({ kind: 'output', label: 'Kết quả' }, 440);
		id = flow?.id ?? uuid();
		name = flow?.name ?? (title || 'Agent mới');
		$nodes = flow ? structuredClone(flow.nodes) : [a, b, c];
		$edges = flow ? structuredClone(flow.edges) : [link(a, b), link(b, c)];
		selected = $nodes.find((n) => n.data.kind === 'ai')?.id ?? '';
		input = id === 'demo-revenue' ? 'Doanh thu tháng 5 tăng bao nhiêu?' : '';
		thread = uuid();
		traceOpen = id === 'demo-revenue';
		status = '';
	}
	function insert(data: Step) {
		const target =
			data.kind === 'skill'
				? ($nodes.find((n) => n.id === selected && n.data.kind === 'ai') ??
					$nodes.find((n) => n.data.kind === 'ai'))
				: $nodes.find((n) => n.data.kind === 'output');
		if (!target) return toast.error('Thêm bước AI trước khi chọn kỹ năng.');
		const before = $edges.find((e) => e.target === target.id);
		const item = block(data, target.position.x);
		item.position.y = target.position.y;
		$nodes = [
			...$nodes.map((n) =>
				n.position.x >= item.position.x
					? { ...n, position: { ...n.position, x: n.position.x + 220 } }
					: n
			),
			item
		];
		$edges = [
			...$edges.map((e) => (e === before ? { ...e, target: item.id } : e)),
			link(item, target)
		];
		selected = item.id;
	}
	function remove() {
		const before = $edges.find((e) => e.target === selected),
			after = $edges.find((e) => e.source === selected);
		$edges = $edges.filter((e) => e.target !== selected && e.source !== selected);
		if (before && after) $edges = [...$edges, { ...before, target: after.target }];
		$nodes = $nodes.filter((n) => n.id !== selected);
		selected = '';
	}
	function snapshot(): Workflow {
		return {
			id,
			name: name.trim(),
			nodes: $nodes.map(({ id, type, position, data, style, sourcePosition, targetPosition }) => ({
				id,
				type,
				position,
				data: { ...data },
				style,
				sourcePosition,
				targetPosition
			})),
			edges: $edges.map(({ id, source, target }) => ({ id, source, target }))
		};
	}
	async function save(next: Workflow[]) {
		if (busy) return;
		busy = true;
		try {
			const response = await updateUserSettings(getAccessToken(), { ui: { agentWorkflows: next } });
			if (!response?.ui?.agentWorkflows) throw Error('Không lưu được thay đổi.');
			settings.set({ ...$settings, agentWorkflows: next });
			toast.success('Đã lưu thay đổi');
		} catch (e) {
			toast.error(String(e));
		} finally {
			busy = false;
		}
	}
	async function run() {
		if (!input.trim() || busy) return;
		const turn: Turn = {
			privateRun: !remember,
			id: uuid(),
			flowId: id,
			thread,
			name,
			start: Date.now(),
			ms: 0,
			input: input.trim(),
			answer: '',
			trace: []
		};
		busy = true;
		traceOpen = true;
		input = '';
		status = 'Đang chạy…';
		try {
			turn.answer = await execute(
				snapshot(),
				turn.input,
				async (body) => {
					const response = await generateOpenAIChatCompletion(getAccessToken(), body);
					const message = response?.choices?.[0]?.message;
					return { content: message?.content, tool_calls: message?.tool_calls };
				},
				(event) => {
					turn.trace.push(event);
					status = turn.trace.map((t) => t.label).join(' → ');
				},
				[...conversation].reverse()
			);
		} catch (e) {
			turn.error = String(e);
		} finally {
			turn.ms = Date.now() - turn.start;
			history = [turn, ...history].slice(0, 40);
			persist();
			busy = false;
			status = '';
		}
	}
</script>

<section class="aw flex h-full min-w-0 flex-1 flex-col text-sm dark:bg-base-900">
	{#if !allowed}<p>Bạn cần quyền sử dụng Skill Hub.</p>
	{:else if !id}
		<div class="mx-auto w-full max-w-5xl overflow-auto p-5 md:p-10">
			<header>
				{#if !$showSidebar}<button on:click={() => showSidebar.set(true)} aria-label="Mở thanh bên"
						>☰</button
					>{/if}
				<h1 class="flex-1 text-2xl font-semibold">Agent Workspace</h1>
				<button class="primary" on:click={() => open()}>＋ Tạo Agent</button>
			</header>
			<button
				class="my-3 w-full bg-violet-500/10 text-left"
				on:click={() => open(flows.find((f) => f.id === 'demo-revenue') ?? demoFlow())}
				><strong>Demo · Doanh thu →</strong>
				<p>Tra cứu số liệu mẫu · Tính tăng trưởng · Viết báo cáo · Xem trace</p></button
			>
			<nav class="my-6 flex gap-2 border-b dark:border-base-700">
				{#each ['Agent của tôi', 'Mẫu có sẵn', 'Lịch sử hội thoại'] as t}
					<button class:active={tab === t} on:click={() => (tab = t)}>{t}</button>
				{/each}
			</nav>
			{#if tab === 'Lịch sử hội thoại'}
				<div class="mb-4 flex items-center justify-between">
					<small>40 lượt gần nhất trên trình duyệt này · Mới nhất trước</small><button
						on:click={clearHistory}>Xóa lịch sử</button
					>
				</div>
				{#if chosen}
					<button class="mb-3" on:click={() => (chosen = '')}>← Tất cả hội thoại</button>
					<History turns={history.filter((t) => t.thread === chosen)} {resume} />
				{:else}
					{#each threads as t}
						<article class="mb-3">
							<button class="w-full text-left" on:click={() => (chosen = t.thread)}
								><strong
									>{t.name} · {history.filter((x) => x.thread === t.thread).length} lượt</strong
								>
								<p class="truncate">{t.input}</p>
								<small>{new Date(t.start).toLocaleString('vi-VN')} · Xem hội thoại và trace →</small
								></button
							>
						</article>
					{:else}Chưa có hội thoại.{/each}
				{/if}
			{:else}
				{#if tab === 'Agent của tôi' && !flows.length}<p class="mb-5 text-base-500">
						Tạo Agent đầu tiên hoặc bắt đầu từ một mẫu bên dưới.
					</p>{/if}
				<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
					{#if tab === 'Agent của tôi' && flows.length}
						{#each flows as f}
							<article>
								<button class="w-full text-left" on:click={() => open(f)}
									><strong>{f.name}</strong>
									<p>{f.nodes.length} bước</p></button
								>
								<button
									disabled={busy}
									class="text-red-500"
									on:click={() => {
										if (confirm('Xóa ' + f.name + '?')) save(flows.filter((x) => x.id !== f.id));
									}}>Xóa</button
								>
							</article>
						{/each}
					{:else}
						{#each templates as title}
							<article>
								<button class="w-full text-left" on:click={() => open(undefined, title)}
									><div class="mb-5 text-violet-600">◉ ── ◇ ── ◎</div>
									<strong>{title}</strong>
									<p>Dùng mẫu →</p></button
								>
							</article>
						{/each}
					{/if}
				</div>{/if}
		</div>
	{:else}
		<header class="flex-wrap p-3">
			<button
				disabled={busy}
				on:click={() => {
					if (confirm('Về danh sách? Các thay đổi chưa lưu sẽ bị mất.')) id = '';
				}}>← Danh sách</button
			>
			<button class:active={traceOpen} on:click={() => (traceOpen = !traceOpen)}
				>{traceOpen ? 'Cấu hình' : 'Hội thoại & trace'}</button
			>
			<input aria-label="Tên Agent" class="min-w-24 flex-1 font-semibold" bind:value={name} />
			<button
				class="primary"
				disabled={busy || !name.trim()}
				on:click={() => save([snapshot(), ...flows.filter((f) => f.id !== id)])}>Lưu</button
			>
		</header>
		<div class="flex min-h-0 flex-1 flex-col overflow-auto md:flex-row">
			<div class="relative min-h-80 flex-1 bg-base-50 dark:bg-base-950">
				{#key id}
					<SvelteFlow
						{nodes}
						{edges}
						fitView
						fitViewOptions={{ padding: 0.25 }}
						deleteKey={null}
						on:nodeclick={(e) => (selected = e.detail.node.id)}
						on:edgeclick={(e) => {
							if (confirm('Gỡ kết nối này?'))
								$edges = $edges.filter((x) => x.id !== e.detail.edge.id);
						}}
					>
						<Background /><Controls />
					</SvelteFlow>
				{/key}
			</div>
			<aside class="flex w-full shrink-0 flex-col gap-3 overflow-y-auto p-4" class:wide={traceOpen}>
				{#if !traceOpen}
					{#if !demo}
						<strong>Thêm bước</strong>
						<button class="active" on:click={() => insert(ai())}>＋ AI Agent</button>
						<select
							aria-label="Thêm kỹ năng"
							on:change={(e) => {
								const s = skills.find((x) => x.id === e.currentTarget.value);
								if (s) insert({ kind: 'skill', label: s.name, skill: s.id });
								e.currentTarget.value = '';
							}}
						>
							<option value="">＋ Kỹ năng đã nhập ({skills.length})</option>
							{#each skills as s}<option value={s.id}>{s.name}</option>{/each}</select
						>
						<small
							>Chọn bước AI trước khi thêm kỹ năng. Kéo từ cổng ra đến cổng vào để nối. Nhấn đường
							nối để gỡ.</small
						>
					{/if}
					{#if index >= 0}
						<strong>{$nodes[index].data.label}</strong>
						{#if $nodes[index].data.kind === 'ai'}
							<select aria-label="Model" bind:value={$nodes[index].data.model}>
								<option value={undefined}>Chọn model</option>
								{#if demo}<option value={localModel}>Mẫu cục bộ · Không gọi AI</option>{/if}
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
						{#if !demo && ['ai', 'skill'].includes($nodes[index].data.kind)}<button
								class="text-red-500"
								on:click={remove}>Xóa bước</button
							>{/if}
					{/if}
				{/if}
				{#if demo}<small
						>Dữ liệu mẫu tháng 2–6 · {$nodes.find((n) => n.data.kind === 'ai')?.data.model ===
						localModel
							? 'Mẫu cục bộ, không gọi AI.'
							: 'Gửi nội dung đến model đã chọn.'}</small
					>{/if}
				<header>
					<strong class="flex-1">Hội thoại</strong><button
						disabled={busy}
						on:click={() => {
							thread = uuid();
							input = '';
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
				<textarea disabled={busy} rows="2" placeholder="Nhập nội dung thử nghiệm" bind:value={input}
				></textarea>
				<label class="text-xs"
					><input
						type="checkbox"
						disabled={busy || conversation.length > 0}
						bind:checked={remember}
					/> Lưu hội thoại và trace trên trình duyệt này (chọn trước lượt đầu)</label
				>
				<small>Model nhận tối đa 5 lượt trước. Tránh nhập thông tin bí mật.</small>
				<button class="primary" disabled={busy || !input.trim()} on:click={run}>▶ Chạy thử</button>
				{#if status}<small aria-live="polite">{status}</small>{/if}
				{#if traceOpen}<History turns={conversation} />{/if}
			</aside>
		</div>
	{/if}
</section>

<style>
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
	.aw :global(.svelte-flow__node.selected) {
		outline: 3px solid #9675ff66;
		outline-offset: 3px;
	}
	.aw :global(.svelte-flow__handle) {
		width: 10px;
		height: 10px;
	}
</style>
