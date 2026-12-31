<script lang="ts">
	import { getContext, onMount, tick } from 'svelte';
	import { workflowHookUrl } from '$lib/apis/workflows';
	import ScheduleTrigger from '$lib/components/automations/ScheduleTrigger.svelte';
	import type { ResourceContext } from './canvas';
	import { methods } from './exchange';
	import { fieldTypes, type McpField } from './mcp';
	import type { Step } from './workflow';
	export let data: Step;
	export let change: (patch: Partial<Step>) => void;
	const { resources, renewHook } = getContext<ResourceContext>('resources');
	const everyMinutes = /^RRULE:FREQ=MINUTELY;INTERVAL=(\d+)$/;

	let fields: ScheduleTrigger | undefined;
	let frequency = 'DAILY';
	let kind = '';
	let minutes = 15;
	let copied = false;
	onMount(async () => {
		if (!data.schedule) return;
		const every = data.schedule.match(everyMinutes);
		if (every) {
			minutes = Number(every[1]);
			kind = 'MINUTES';
			return;
		}
		kind = 'REPEAT';
		await tick();
		fields?.parseRrule(data.schedule);
		await tick();
		if (['ONCE', 'CUSTOM'].includes(frequency)) kind = frequency;
	});
	async function setKind(next: string) {
		kind = next;
		if (next === 'ONCE' || next === 'CUSTOM') frequency = next;
		else if (next === 'REPEAT') frequency = 'DAILY';
		await tick();
		await store();
	}
	async function store() {
		// The schedule fields pass their values up only after this event.
		await tick();
		change({
			schedule:
				kind === 'MINUTES'
					? 'RRULE:FREQ=MINUTELY;INTERVAL=' + Math.max(1, Math.round(minutes) || 1)
					: kind
						? fields?.buildRrule()
						: undefined
		});
	}
	const webhook = (patch: Partial<NonNullable<Step['webhook']>>) =>
		change({ webhook: { method: 'POST', respond: 'now', ...data.webhook, ...patch } });
	const mcp = (patch: Partial<NonNullable<Step['mcp']>>) =>
		change({ mcp: { description: '', ...data.mcp, ...patch } });
	const setFields = (next: McpField[]) =>
		mcp({ fields: next.length ? next : undefined, message: undefined });
	const setField = (at: number, patch: Partial<McpField>) =>
		setFields((data.mcp?.fields ?? []).map((f, i) => (i === at ? { ...f, ...patch } : f)));
	$: saved = $resources.saved;
	$: url = saved?.is_active && saved.webhook_token && data.webhook ? workflowHookUrl(saved) : '';
	async function copy() {
		await navigator.clipboard.writeText(url);
		copied = true;
		setTimeout(() => (copied = false), 2000);
	}
</script>

<small>Luồng luôn chạy được bằng tin nhắn. Lịch, webhook và MCP hoạt động khi luồng được bật.</small
>
<fieldset disabled={!$resources.access.schedule && !data.schedule}>
	<legend>Lịch chạy</legend>
	<select aria-label="Lịch chạy" value={kind} on:change={(e) => setKind(e.currentTarget.value)}>
		<option value="">Không theo lịch</option>
		<option value="MINUTES">Mỗi vài phút</option>
		<option value="REPEAT">Theo giờ, ngày, tuần hoặc tháng</option>
		<option value="ONCE">Một lần</option>
		<option value="CUSTOM">Quy tắc RRULE</option>
	</select>
	{#if kind === 'MINUTES'}
		<label
			>Số phút giữa hai lượt<input
				type="number"
				min="1"
				bind:value={minutes}
				on:change={store}
			/></label
		>
	{:else if kind}
		<div class="schedule">
			<ScheduleTrigger bind:this={fields} bind:frequency onChange={store} />
		</div>
	{/if}
	{#if kind}<label
			>Nội dung gửi vào luồng<textarea
				rows="2"
				placeholder="Để trống: gửi thời điểm chạy"
				value={data.message ?? ''}
				on:input={(e) => change({ message: e.currentTarget.value || undefined })}
			></textarea></label
		>{/if}
	{#if saved?.is_active && saved.next_run_at}<small
			>Lượt kế tiếp: {new Date(saved.next_run_at / 1e6).toLocaleString('vi-VN')}</small
		>{/if}
	{#if !$resources.access.schedule}<small
			>Quản trị viên chưa cho phép tài khoản này dùng tự động hóa.</small
		>{/if}
</fieldset>
<fieldset disabled={!$resources.access.webhook && !data.webhook}>
	<legend>Webhook</legend>
	<label class="check"
		><input
			type="checkbox"
			checked={!!data.webhook}
			on:change={(e) => (e.currentTarget.checked ? webhook({}) : change({ webhook: undefined }))}
		/> Nhận yêu cầu HTTP từ hệ thống khác</label
	>
	{#if data.webhook}
		<div class="pair">
			<label
				>Method<select
					value={data.webhook.method}
					on:change={(e) => webhook({ method: e.currentTarget.value })}
				>
					{#each methods as m}<option>{m}</option>{/each}
				</select></label
			>
			<label
				>Trả lời<select
					value={data.webhook.respond}
					on:change={(e) => webhook({ respond: e.currentTarget.value === 'end' ? 'end' : 'now' })}
				>
					<option value="now">Ngay khi nhận</option>
					<option value="end">Kết quả của luồng</option>
				</select></label
			>
		</div>
		{#if url}
			<label>Địa chỉ<input readonly value={url} on:focus={(e) => e.currentTarget.select()} /></label
			>
			<div class="actions">
				<button type="button" on:click={copy}>{copied ? 'Đã sao chép' : 'Sao chép'}</button>
				<button
					type="button"
					on:click={() => {
						if (confirm('Tạo địa chỉ mới? Địa chỉ hiện tại ngừng hoạt động ngay.')) renewHook();
					}}>Đổi địa chỉ</button
				>
			</div>
			<small>Ai có địa chỉ này đều chạy được luồng. Không chia sẻ công khai.</small>
		{:else}<small>Lưu và bật luồng để nhận địa chỉ.</small>{/if}
		<small
			>Dùng {'{{ $json.body.trường }}'}, {'{{ $json.query.tên }}'} hoặc {'{{ $json.headers.tên }}'} ở
			các bước sau.</small
		>
	{/if}
	{#if !$resources.access.webhook}<small
			>Quản trị viên chưa cho phép tài khoản này dùng webhook.</small
		>{/if}
</fieldset>
<fieldset disabled={!$resources.access.webhook && !data.mcp}>
	<legend>MCP</legend>
	<label class="check"
		><input
			type="checkbox"
			checked={!!data.mcp}
			on:change={(e) => change({ mcp: e.currentTarget.checked ? { description: '' } : undefined })}
		/> Cho ứng dụng AI gọi qua MCP</label
	>
	{#if data.mcp}
		<label
			>Mô tả cho AI<textarea
				rows="3"
				placeholder="Agent này làm gì và khi nào nên gọi. Ví dụ: Phân loại yêu cầu của khách và soạn câu trả lời."
				value={data.mcp.description}
				on:input={(e) => mcp({ description: e.currentTarget.value })}
			></textarea></label
		>
		{#each data.mcp.fields ?? [] as f, i}
			<div class="field">
				<div class="pair">
					<input
						aria-label="Tên đầu vào"
						placeholder="so_ngay"
						maxlength="64"
						value={f.name}
						on:input={(e) => setField(i, { name: e.currentTarget.value.trim() })}
					/>
					<select
						aria-label="Kiểu đầu vào"
						value={f.type}
						on:change={(e) => setField(i, { type: e.currentTarget.value as McpField['type'] })}
					>
						{#each Object.entries(fieldTypes) as [type, t]}<option value={type}>{t.name}</option
							>{/each}
					</select>
				</div>
				<input
					aria-label="Ý nghĩa của đầu vào"
					placeholder="Ý nghĩa, ví dụ: số ngày cần xem"
					value={f.note ?? ''}
					on:input={(e) => setField(i, { note: e.currentTarget.value || undefined })}
				/>
				<div class="actions">
					<label class="check"
						><input
							type="checkbox"
							checked={!f.optional}
							on:change={(e) => setField(i, { optional: !e.currentTarget.checked || undefined })}
						/> Bắt buộc</label
					>
					<button
						type="button"
						on:click={() => setFields((data.mcp?.fields ?? []).filter((_, j) => j !== i))}
						>Xóa đầu vào</button
					>
				</div>
			</div>
		{:else}
			<label
				>Nội dung AI gửi vào<input
					placeholder="Ví dụ: số ngày cần xem, chỉ ghi số"
					value={data.mcp.message ?? ''}
					on:input={(e) => mcp({ message: e.currentTarget.value || undefined })}
				/></label
			>
			<small>AI gửi một đoạn chữ, như khi bạn nhắn tin cho luồng.</small>
		{/each}
		<div class="actions">
			<button
				type="button"
				on:click={() => setFields([...(data.mcp?.fields ?? []), { name: '', type: 'text' }])}
				>＋ Thêm đầu vào có tên</button
			>
		</div>
		{#if data.mcp.fields?.length}<small
				>Dùng {'{{ $json.' + (data.mcp.fields[0].name || 'tên') + ' }}'} ở các bước sau. Tin nhắn và lịch
				không có các đầu vào này.</small
			>{/if}
		<small
			>Lấy địa chỉ và khóa ở nút “Kết nối MCP” ngoài danh sách. Ứng dụng AI đọc được kết quả của
			luồng.</small
		>
	{/if}
	{#if !$resources.access.webhook}<small
			>Quản trị viên chưa cho phép tài khoản này nhận yêu cầu từ bên ngoài.</small
		>{/if}
</fieldset>

<style>
	.schedule {
		border: 1px solid #8886;
		border-radius: 8px;
		padding: 6px 10px;
	}
	.actions {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.field {
		display: grid;
		gap: 6px;
		padding-bottom: 8px;
		border-bottom: 1px solid #8884;
	}
	.pair {
		display: grid;
		grid-template-columns: 1fr 1.4fr;
		gap: 8px;
	}
</style>
