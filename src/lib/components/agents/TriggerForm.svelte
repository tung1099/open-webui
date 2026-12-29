<script lang="ts">
	import { getContext, onMount, tick } from 'svelte';
	import { workflowHookUrl } from '$lib/apis/workflows';
	import ScheduleTrigger from '$lib/components/automations/ScheduleTrigger.svelte';
	import type { ResourceContext } from './canvas';
	import { methods } from './exchange';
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
	$: saved = $resources.saved;
	$: url = saved?.is_active && saved.webhook_token && data.webhook ? workflowHookUrl(saved) : '';
	async function copy() {
		await navigator.clipboard.writeText(url);
		copied = true;
		setTimeout(() => (copied = false), 2000);
	}
</script>

<small>Luồng luôn chạy được bằng tin nhắn. Lịch và webhook hoạt động khi luồng được bật.</small>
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

<style>
	.schedule {
		border: 1px solid #8886;
		border-radius: 8px;
		padding: 6px 10px;
	}
	.actions {
		display: flex;
		gap: 8px;
	}
	.pair {
		display: grid;
		grid-template-columns: 1fr 1.4fr;
		gap: 8px;
	}
</style>
