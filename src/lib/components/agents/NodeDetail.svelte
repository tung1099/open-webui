<script lang="ts">
	import { onMount } from 'svelte';
	import { looks } from './canvas';
	import Items from './Items.svelte';
	import NodeForm from './NodeForm.svelte';
	import { itemsOf, portsOf, type Step, type Trace } from './workflow';
	export let data: Step;
	/** The runs of this step in the last run of the flow, more than one inside a loop. */
	export let events: Trace[];
	export let sample: unknown[] | undefined;
	export let outputs: Map<string, unknown[]>;
	export let hideModel: boolean;
	export let busy: boolean;
	export let notice: string;
	export let change: (patch: Partial<Step>) => void;
	export let run: () => void;
	export let stop: () => void;
	export let close: () => void;
	let dialog: HTMLDialogElement;
	let round = -1;
	onMount(() => dialog.showModal());
	$: event = events.at(round) ?? events.at(-1);
	$: canPin = ['ai', 'http', 'set', 'code', 'subflow', 'list', 'merge', 'filter', 'mail'].includes(
		data.kind
	);
	$: pinned = data.pin !== undefined;
	$: received = events.length > 1 ? event?.received : sample;
	$: ports = pinned
		? [{ label: '', items: Array.isArray(data.pin) ? data.pin : [data.pin] }]
		: portsOf(data).flatMap((port) => {
				const items = event?.result?.[port.id ?? 'main'];
				return items ? [{ label: port.label, items }] : [];
			});
	$: result = itemsOf(event);
</script>

<dialog
	bind:this={dialog}
	aria-label={'Chi tiết ' + data.label}
	on:cancel|preventDefault={close}
	on:click={(e) => e.target === dialog && close()}
>
	<div class="frame">
		<header>
			<b style="color:{looks[data.kind].color}">{looks[data.kind].icon}</b>
			<strong>{data.label}</strong><small>{looks[data.kind].name}</small>
			{#if events.length > 1}<select
					aria-label="Lượt chạy của bước"
					value={events.indexOf(event ?? events[0])}
					on:change={(e) => (round = Number(e.currentTarget.value))}
				>
					{#each events as item, i}<option value={i}
							>Lượt {i + 1}/{events.length}{item.error ? ' · lỗi' : ''}</option
						>{/each}
				</select>{/if}
			{#if busy}<button class="primary" on:click={stop}>■ Dừng</button>
			{:else}<button class="primary" on:click={run}>▶ Chạy tới bước này</button>{/if}
			<button aria-label="Đóng" on:click={close}>✕</button>
		</header>
		<section>
			<h4>Đầu vào</h4>
			{#if received}<Items items={received} />
			{:else}<p>Chưa có dữ liệu. Chạy tới bước này để xem.</p>{/if}
		</section>
		<section class="main">
			<h4>Tham số</h4>
			<NodeForm {data} {change} {sample} {outputs} {hideModel} />
		</section>
		<section aria-live="polite">
			<h4>
				Đầu ra {#if event && !pinned}<small
						>{event.status === 'running' ? 'Đang chạy…' : event.ms + ' ms'}{event.httpStatus
							? ' · HTTP ' + event.httpStatus
							: ''}{event.tokens ? ' · ' + event.tokens + ' token' : ''}{event.retried
							? ' · đã thử lại ' + event.retried + ' lần'
							: ''}</small
					>{/if}
			</h4>
			{#if notice}<p class="error" role="alert">{notice}</p>{/if}
			{#if pinned}<p>
					📌 Khi chạy từ trình soạn, bước này dùng đầu ra đã ghim. Lịch, webhook và MCP bỏ qua ghim.
				</p>
				<button on:click={() => change({ pin: undefined })}>Bỏ ghim</button>
			{:else if canPin && !busy && event?.status === 'success' && result?.length}<button
					on:click={() => change({ pin: result })}>📌 Ghim đầu ra này</button
				>{/if}
			{#if event?.error && !pinned}<p class="error" role="alert">{event.error}</p>{/if}
			{#if event?.truncated && !pinned}<p>Dữ liệu quá dài nên chỉ hiện một phần.</p>{/if}
			{#if event?.calls?.length && !pinned}
				<h5>Công cụ đã gọi</h5>
				{#each event.calls as call}<details>
						<summary>{call.name}</summary>
						<pre>{JSON.stringify(call.arguments, null, 2)}</pre>
						<pre>{call.output}</pre>
					</details>{/each}
			{/if}
			{#if event?.logs && !pinned}<h5>Nhật ký print</h5>
				<pre>{event.logs}</pre>{/if}
			{#each ports as port}
				{#if port.label}<h5>{port.label}</h5>{/if}
				<Items items={port.items} />
			{:else}{#if !event}<p>Chưa chạy.</p>
				{:else if event.status === 'success'}<p>Không có mục nào đi tiếp.</p>{/if}{/each}
		</section>
	</div>
</dialog>

<style>
	dialog {
		margin: auto;
		width: min(1240px, 94vw);
		height: min(760px, 88vh);
		border-radius: 14px;
		background: #fff;
		color: #24243a;
		font-size: 14px;
		overflow: hidden;
	}
	:global(.dark) dialog {
		background: #1d1e26;
		color: #ececf4;
	}
	dialog::backdrop {
		background: #0b0b1499;
	}
	.frame {
		height: 100%;
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr) minmax(0, 1fr);
		grid-template-rows: auto minmax(0, 1fr);
	}
	header {
		grid-column: 1 / -1;
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 12px 16px;
		border-bottom: 1px solid #8884;
	}
	header strong {
		overflow-wrap: anywhere;
	}
	header small {
		flex: 1;
	}
	header select {
		border: 1px solid #8886;
		border-radius: 8px;
		padding: 6px 8px;
		background: transparent;
	}
	:global(.dark) option {
		background: #25262f;
	}
	section {
		overflow: auto;
		padding: 16px;
		background: #8881;
	}
	.main {
		background: none;
		border-inline: 1px solid #8884;
	}
	h4 {
		font-weight: 700;
		margin-bottom: 12px;
	}
	h5 {
		font-weight: 600;
		margin: 12px 0 4px;
	}
	pre {
		white-space: pre-wrap;
		overflow-wrap: anywhere;
		font: 12px/1.6 monospace;
	}
	p,
	small {
		opacity: 0.75;
		margin-bottom: 8px;
	}
	small {
		font-weight: 400;
		margin: 0;
	}
	.error {
		color: #d75249;
		opacity: 1;
		overflow-wrap: anywhere;
	}
	button {
		padding: 7px 12px;
		border-radius: 8px;
		background: #8461ed20;
	}
	section > button {
		margin-bottom: 10px;
	}
	.primary {
		background: #6546ce;
		color: #fff;
	}
	@media (max-width: 767px) {
		.frame {
			display: block;
			overflow: auto;
		}
		header {
			flex-wrap: wrap;
		}
		.main {
			border: 0;
		}
	}
</style>
