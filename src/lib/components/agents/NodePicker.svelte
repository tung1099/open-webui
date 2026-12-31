<script lang="ts">
	import { onMount } from 'svelte';
	import { looks } from './canvas';
	import type { Step } from './workflow';
	export let first: boolean;
	export let anchor: string;
	export let skills: { name: string; id: string }[];
	export let models: { name?: string; id: string }[];
	export let start: (step: Partial<Step>) => void;
	export let close: () => void;
	export let add: (s: Step) => void;
	let query = '';
	let field: HTMLInputElement;
	onMount(() => field.focus({ preventScroll: true }));
	const normalize = (s: string) =>
		s
			.toLowerCase()
			.normalize('NFD')
			.replace(/[\u0300-\u036f]/g, '')
			.replaceAll('đ', 'd');
	$: key = normalize(query.trim());
	$: matches = (s: string) => normalize(s).includes(key);
	const groups: {
		name: string;
		nodes: { title: string; step: Step; note: string; keys: string }[];
	}[] = [
		{
			name: 'Kết nối',
			nodes: [
				{
					title: 'HTTP Request',
					step: { kind: 'http', label: 'HTTP Request', method: 'GET', url: '' },
					note: 'Gọi một API và chuyển phản hồi cho bước sau.',
					keys: 'http request api rest gọi url'
				},
				{
					title: 'Đọc email',
					step: { kind: 'mail', label: 'Đọc email', query: 'in:inbox', hours: '24', count: 50 },
					note: 'Tìm và đọc thư trong Gmail. Không đánh dấu đã đọc.',
					keys: 'đọc email mail thư gmail imap hộp thư inbox'
				},
				{
					title: 'Gửi email',
					step: { kind: 'sendmail', label: 'Gửi email', subject: '', value: '{{ $json }}' },
					note: 'Gửi thư từ Gmail, có thể kèm bản Word.',
					keys: 'gửi email mail thư gmail smtp send word báo cáo'
				},
				{
					title: 'Công cụ MCP',
					step: { kind: 'mcp', label: 'Công cụ MCP' },
					note: 'Gọi một công cụ của máy chủ MCP bên ngoài.',
					keys: 'mcp công cụ tool máy chủ server deepwiki connector'
				},
				{
					title: 'Luồng con',
					step: { kind: 'subflow', label: 'Luồng con' },
					note: 'Chạy một luồng đã lưu và nhận kết quả.',
					keys: 'luồng con subworkflow execute workflow gọi luồng'
				}
			]
		},
		{
			name: 'Dữ liệu',
			nodes: [
				{
					title: 'Edit Fields',
					step: { kind: 'set', label: 'Edit Fields', value: '{{ $json }}' },
					note: 'Tạo hoặc đổi trường bằng biểu thức.',
					keys: 'edit fields set biến đổi dữ liệu mẫu văn bản'
				},
				{
					title: 'Code',
					step: { kind: 'code', label: 'Code', code: '[{**item} for item in items]' },
					note: 'Xử lý các mục bằng Python.',
					keys: 'code python script mã lập trình function'
				},
				{
					title: 'Danh sách',
					step: { kind: 'list', label: 'Danh sách', operation: 'split' },
					note: 'Tách, gom, sắp xếp, giới hạn hoặc bỏ trùng.',
					keys: 'danh sách list split aggregate sort limit unique tách gom sắp xếp giới hạn trùng'
				},
				{
					title: 'Merge',
					step: { kind: 'merge', label: 'Merge', mode: 'append' },
					note: 'Ghép dữ liệu từ nhiều nhánh.',
					keys: 'merge ghép gộp nhánh join'
				}
			]
		},
		{
			name: 'Điều khiển',
			nodes: [
				{
					title: 'IF',
					step: {
						kind: 'if',
						label: 'IF',
						conditions: [{ left: '{{ $json }}', op: 'contains', right: '' }]
					},
					note: 'Rẽ nhánh Đúng hoặc Sai theo điều kiện.',
					keys: 'if điều kiện rẽ nhánh logic'
				},
				{
					title: 'Switch',
					step: {
						kind: 'switch',
						label: 'Switch',
						left: '{{ $json }}',
						rules: [{ op: 'equals', right: '' }]
					},
					note: 'Chọn một trong nhiều nhánh.',
					keys: 'switch nhiều nhánh rẽ case router'
				},
				{
					title: 'Filter',
					step: {
						kind: 'filter',
						label: 'Filter',
						conditions: [{ left: '{{ $json }}', op: 'contains', right: '' }]
					},
					note: 'Chỉ giữ các mục thỏa điều kiện.',
					keys: 'filter lọc điều kiện'
				},
				{
					title: 'Lặp',
					step: { kind: 'loop', label: 'Lặp', size: 1 },
					note: 'Chạy một nhóm bước cho từng mục hoặc từng nhóm mục.',
					keys: 'lặp loop over items split in batches vòng lặp'
				},
				{
					title: 'Wait',
					step: { kind: 'wait', label: 'Wait', seconds: '5' },
					note: 'Chờ một khoảng thời gian.',
					keys: 'wait chờ delay tạm dừng'
				},
				{
					title: 'Dừng và báo lỗi',
					step: { kind: 'stop', label: 'Dừng và báo lỗi', value: '' },
					note: 'Kết thúc luồng với một thông báo lỗi.',
					keys: 'dừng và báo lỗi stop and error'
				}
			]
		}
	];
	const triggers: {
		title: string;
		icon: string;
		note: string;
		keys: string;
		step: Partial<Step>;
	}[] = [
		{
			title: 'Tin nhắn',
			icon: '↗',
			note: 'Nhập yêu cầu và bấm Chạy thử.',
			keys: 'chat trigger thủ công manual tin nhắn đầu vào chạy thử',
			step: {}
		},
		{
			title: 'Lịch',
			icon: '◷',
			note: 'Tự chạy theo giờ, ngày, tuần hoặc tháng.',
			keys: 'lịch schedule cron hẹn giờ định kỳ',
			step: { label: 'Lịch', schedule: 'RRULE:FREQ=DAILY;BYHOUR=9;BYMINUTE=0' }
		},
		{
			title: 'Webhook',
			icon: '⇥',
			note: 'Chạy khi hệ thống khác gửi yêu cầu HTTP.',
			keys: 'webhook http nhận yêu cầu api',
			step: { label: 'Webhook', webhook: { method: 'POST', respond: 'now' } }
		},
		{
			title: 'MCP',
			icon: '✦',
			note: 'Chạy khi Claude, Cursor hoặc ứng dụng AI khác gọi.',
			keys: 'mcp claude cursor ai công cụ tool gọi agent',
			step: { label: 'MCP', mcp: { description: '' } }
		}
	];
	$: shown = groups
		.map((g) => ({ ...g, nodes: g.nodes.filter((n) => matches(n.keys)) }))
		.filter((g) => g.nodes.length);
	$: filtered = skills.filter((s) => matches('skill kỹ năng ' + s.name + ' ' + s.id));
	$: choices = models.filter((m) => matches('model mô hình ' + m.name + ' ' + m.id));
</script>

<header>
	<strong>{first ? 'Bắt đầu luồng bằng cách nào?' : 'Thêm node'}</strong>
	{#if !first}<button aria-label="Đóng thư viện node" on:click={close}>×</button>{/if}
</header>
<p>
	{first ? 'Chọn bước kích hoạt. Có thể bật thêm lịch, webhook và MCP sau.' : 'Chèn sau ' + anchor}
</p>
<input
	type="search"
	aria-label="Tìm node"
	placeholder={first ? 'Tìm bước kích hoạt…' : 'Tìm node, model, kỹ năng…'}
	bind:this={field}
	bind:value={query}
	on:keydown={(e) => {
		if (e.key === 'Escape' && !first) close();
	}}
/>
{#if first}
	<h4>Kích hoạt</h4>
	{#each triggers.filter((t) => matches(t.keys)) as t}
		<button on:click={() => start(t.step)}
			><i>{t.icon}</i><span>{t.title}<small>{t.note}</small></span></button
		>
	{:else}<p>
			Không tìm thấy bước kích hoạt phù hợp. <button on:click={() => (query = '')}
				>Xóa tìm kiếm</button
			>
		</p>{/each}
{:else}
	{#if matches('ai agent prompt chỉ dẫn llm')}
		<h4>Trí tuệ nhân tạo</h4>
		<button
			on:click={() => add({ kind: 'ai', label: 'AI Agent', model: models[0]?.id, prompt: '' })}
			><i>AI</i><span>AI Agent<small>Chọn model và viết chỉ dẫn cho bước này.</small></span></button
		>
	{/if}
	{#each shown as group}
		<h4>{group.name}</h4>
		{#each group.nodes as node}<button on:click={() => add(structuredClone(node.step))}
				><i style="color:{looks[node.step.kind].color}">{looks[node.step.kind].icon}</i><span
					>{node.title}<small>{node.note}</small></span
				></button
			>{/each}
	{/each}
	{#if filtered.length || !key}
		<h4>Skill Hub · {filtered.length}</h4>
		<p>Kỹ năng áp dụng cho AI kế tiếp. Nếu chưa có, hệ thống sẽ thêm AI.</p>
		{#each filtered as s}<button on:click={() => add({ kind: 'skill', skill: s.id, label: s.name })}
				><i class="skill">◇</i><span>{s.name}<small>Kỹ năng · {s.id}</small></span></button
			>
		{:else}<p>Hãy nhập và bật kỹ năng trong Skill Hub.</p>{/each}
	{/if}
	{#if choices.length}
		<h4>AI theo model · {choices.length}</h4>
		{#each choices as m}<button
				on:click={() => add({ kind: 'ai', label: 'AI Agent', model: m.id, prompt: '' })}
				><i>AI</i><span>{m.name || m.id}<small>Thêm Agent dùng model này</small></span></button
			>{/each}
	{/if}
	{#if !choices.length && !filtered.length && !shown.length && !matches('ai agent prompt chỉ dẫn llm')}<p
		>
			Không tìm thấy node phù hợp.
		</p>
		<button on:click={() => (query = '')}>Xóa tìm kiếm</button>{/if}
{/if}

<style>
	header,
	button {
		display: flex;
		align-items: center;
		gap: 12px;
	}
	header {
		justify-content: space-between;
		font-size: 16px;
	}
	header button {
		width: auto;
		font-size: 21px;
		padding: 0 8px;
	}
	input {
		border: 1px solid #9982ed;
		padding: 10px 12px;
		border-radius: 9px;
		width: 100%;
		background: transparent;
	}
	h4 {
		font-size: 11px;
		letter-spacing: 0.08em;
		text-transform: uppercase;
		font-weight: 700;
		opacity: 0.7;
		margin-top: 8px;
	}
	p,
	small {
		font-size: 13px;
		opacity: 0.72;
		line-height: 1.5;
		font-weight: 400;
	}
	small {
		display: block;
	}
	button {
		width: 100%;
		text-align: left;
		border-radius: 10px;
		padding: 10px 6px;
		font-weight: 600;
		overflow-wrap: anywhere;
	}
	button:hover,
	button:focus-visible {
		background: #8672ed19;
	}
	i {
		display: grid;
		place-items: center;
		font: 600 14px sans-serif;
		flex: 0 0 36px;
		height: 36px;
		border-radius: 10px;
		background: #ede9fe;
		color: #6440bd;
	}
	i.skill {
		background: #dbf6ef;
		color: #087e68;
		font-size: 22px;
	}
</style>
