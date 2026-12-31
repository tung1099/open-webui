<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { toast } from 'svelte-sonner';
	import {
		deleteWorkflowRuns,
		getWorkflowRun,
		getWorkflowRuns,
		type WorkflowRun,
		type WorkflowRunSummary
	} from '$lib/apis/workflows';
	import { socket } from '$lib/stores';
	import { getAccessToken } from '$lib/stores/session';
	/** Runs that the schedule, the webhook, an AI app or a failing workflow started. They are kept on the server. */
	export let id: string;
	export let show: (run: WorkflowRun) => void;
	const triggers = { schedule: 'Lịch', webhook: 'Webhook', mcp: 'MCP', error: 'Luồng khác bị lỗi' };
	const states = { running: 'Đang chạy', success: 'Thành công', error: 'Lỗi' };
	let runs: WorkflowRunSummary[] | undefined;
	let shown = '';
	const load = async () => {
		try {
			runs = await getWorkflowRuns(getAccessToken(), id);
		} catch (e) {
			toast.error((e as Error).message);
		}
	};
	const refresh = (event: { workflow_id: string }) => event.workflow_id === id && load();
	onMount(() => {
		load();
		$socket?.on('workflow:run', refresh);
	});
	onDestroy(() => $socket?.off('workflow:run', refresh));
	async function open(run: WorkflowRunSummary) {
		try {
			show(await getWorkflowRun(getAccessToken(), run.id));
			shown = run.id;
		} catch (e) {
			toast.error((e as Error).message);
		}
	}
	async function clear() {
		if (!confirm('Xóa toàn bộ lượt chạy tự động của luồng này?')) return;
		try {
			await deleteWorkflowRuns(getAccessToken(), id);
			await load();
		} catch (e) {
			toast.error((e as Error).message);
		}
	}
</script>

<header>
	<strong>Lượt chạy tự động</strong>
	<button on:click={load}>Tải lại</button>
	{#if runs?.length}<button on:click={clear}>Xóa</button>{/if}
</header>
<small>100 lượt gần nhất do lịch, webhook hoặc MCP chạy. Nhấn một lượt để xem trên sơ đồ.</small>
{#each runs ?? [] as run (run.id)}
	<button class="run" class:active={shown === run.id} on:click={() => open(run)}>
		<i class={run.status}>{run.status === 'success' ? '✓' : run.status === 'error' ? '!' : '…'}</i>
		<span
			>{states[run.status]} · {triggers[run.trigger]}
			<small
				>{new Date(run.started_at).toLocaleString('vi-VN')}{run.finished_at
					? ' · ' + (run.finished_at - run.started_at) + ' ms'
					: ''}</small
			>
			{#if run.error}<small class="failed">{run.error}</small>{/if}</span
		>
	</button>
{:else}{#if runs}<p>Chưa có lượt chạy tự động.</p>{/if}{/each}

<style>
	header {
		display: flex;
		gap: 6px;
		align-items: center;
	}
	header strong {
		flex: 1;
	}
	button {
		padding: 6px 10px;
		border-radius: 8px;
	}
	button:hover,
	.active {
		background: #8461ed20;
	}
	.run {
		display: flex;
		gap: 10px;
		text-align: left;
		width: 100%;
	}
	span {
		min-width: 0;
	}
	small,
	p {
		display: block;
		opacity: 0.75;
		font-size: 12px;
		line-height: 1.5;
		overflow-wrap: anywhere;
	}
	i {
		flex: 0 0 22px;
		height: 22px;
		border-radius: 50%;
		display: grid;
		place-items: center;
		font: 700 12px sans-serif;
		background: #8882;
	}
	.success {
		color: #0b9867;
	}
	.error,
	.failed {
		color: #d75249;
		opacity: 1;
	}
</style>
