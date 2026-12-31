<script lang="ts">
	import {
		Handle,
		Position,
		useEdges,
		useUpdateNodeInternals,
		type NodeProps
	} from '@xyflow/svelte';
	import { getContext, tick } from 'svelte';
	import { looks, type Canvas } from './canvas';
	import { localModel, portsOf, type Step } from './workflow';
	type $$Props = NodeProps;
	export let data: NodeProps['data'];
	export let id: string;
	$$restProps;
	const canvas = getContext<Canvas>('canvas');
	const { readonly, runs, focus } = canvas;
	const edges = useEdges();
	const measure = useUpdateNodeInternals();
	$: step = data as Step;
	$: look = looks[step.kind];
	$: run = $runs.get(id);
	$: ports = portsOf(step).map((port, i, all) => ({
		...port,
		top: (100 * (i + (all.length > 1 ? 0.5 : 1))) / (all.length > 1 ? all.length : 2)
	}));
	// The edges start where the ports were last measured.
	$: if (ports.length) tick().then(() => measure(id));
	$: free = ports.filter(
		(p) => !$edges.some((e) => e.source === id && (e.sourceHandle ?? undefined) === p.id)
	);
	$: detail =
		step.kind === 'ai'
			? step.model === localModel
				? 'Mẫu cục bộ'
				: step.model
			: step.kind === 'http'
				? (step.method ?? 'GET') + ' ' + (step.url ?? '')
				: step.kind === 'sendmail'
					? step.to || 'Gửi cho chính mình'
					: step.kind === 'mcp'
						? (step.tool ?? '')
						: step.kind === 'input'
							? ['Tin nhắn', step.schedule && 'Lịch', step.webhook && 'Webhook', step.mcp && 'MCP']
									.filter(Boolean)
									.join(' · ')
							: '';
	$: middle = !['input', 'output'].includes(step.kind);
</script>

<!-- svelte-ignore a11y-no-static-element-interactions -->
<div
	class="step {step.kind} {run?.status ?? ''}"
	class:selected={$focus === id}
	class:disabled={step.disabled}
	style="--tone:{look.color};height:{Math.max(88, ports.length * 30)}px"
	on:dblclick={() => canvas.open(id)}
>
	{#if step.kind !== 'input'}<Handle type="target" position={Position.Left} />{/if}
	<span class="icon">{look.icon}</span>
	{#if run?.status}<span class="badge" title={run.error || run.ms + ' ms'}
			>{run.status === 'running' ? '…' : run.error ? '!' : '✓'}</span
		>{/if}
	{#if step.pin !== undefined}<span class="pin" title="Đang dùng đầu ra đã ghim">📌</span>{/if}
	{#each ports as port (port.id)}
		<Handle type="source" position={Position.Right} id={port.id} style="top:{port.top}%" />
		{#if port.label}<small class="port" style="top:{port.top}%">{port.label}</small>{/if}
	{/each}
	{#if !$readonly}
		{#each free as port (port.id)}
			<button
				class="plus nodrag nopan"
				class:labelled={port.label}
				style="top:{port.top}%"
				title="Thêm node"
				aria-label={'Thêm node sau ' + step.label + (port.label && ' · ' + port.label)}
				on:click|stopPropagation={() => canvas.add({ id, handle: port.id })}>+</button
			>
		{/each}
		<!-- svelte-ignore a11y-click-events-have-key-events -->
		<div class="tools nodrag nopan" on:click|stopPropagation on:dblclick|stopPropagation>
			<button
				title="Chạy tới bước này"
				aria-label="Chạy tới bước này"
				on:click={() => canvas.runTo(id)}>▶</button
			>
			<button title="Mở chi tiết" aria-label="Mở chi tiết" on:click={() => canvas.open(id)}
				>⚙</button
			>
			{#if middle}
				<button
					title={step.disabled ? 'Bật lại' : 'Tắt bước'}
					aria-label={step.disabled ? 'Bật lại' : 'Tắt bước'}
					on:click={() => canvas.toggle(id)}>⏻</button
				>
				<button title="Nhân bản" aria-label="Nhân bản" on:click={() => canvas.duplicate(id)}
					>⧉</button
				>
				<button title="Xóa" aria-label="Xóa" on:click={() => canvas.remove(id)}>✕</button>
			{/if}
		</div>
	{/if}
	<div class="caption">
		<strong>{step.label}{step.disabled ? ' (Đã tắt)' : ''}</strong>
		{#if detail}<small>{detail}</small>{/if}
	</div>
</div>

<style>
	.step {
		position: relative;
		width: 88px;
		display: grid;
		place-items: center;
		background: #fff;
		border: 2px solid #b9bccb;
		border-radius: 12px;
		color: #24243a;
		box-shadow: 0 2px 6px #1e1b4b14;
	}
	:global(.dark) .step {
		background: #25262f;
		border-color: #62657a;
		color: #ececf4;
	}
	.input {
		border-radius: 40px 12px 12px 40px;
	}
	.output {
		border-radius: 12px 40px 40px 12px;
	}
	.step.selected {
		box-shadow: 0 0 0 5px #8363e640;
	}
	.step.success {
		border-color: #10b981;
	}
	.step.error {
		border-color: #ec5353;
	}
	.step.running {
		border-color: #8363e6;
		animation: pulse 1s ease-in-out infinite alternate;
	}
	@keyframes pulse {
		to {
			box-shadow: 0 0 0 7px #8363e640;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.step.running {
			animation: none;
		}
	}
	.disabled .icon {
		opacity: 0.35;
		filter: grayscale(1);
	}
	.step.disabled {
		border-style: dashed;
	}
	.icon {
		color: var(--tone);
		font: 700 32px/1 sans-serif;
	}
	:global(.dark) .icon {
		filter: brightness(1.45);
	}
	.badge,
	.pin {
		position: absolute;
		bottom: 5px;
		right: 7px;
		font: 700 13px/1 sans-serif;
	}
	.pin {
		right: auto;
		left: 7px;
	}
	.success .badge {
		color: #0b9867;
	}
	.error .badge {
		color: #ec5353;
	}
	.caption {
		position: absolute;
		top: calc(100% + 7px);
		left: 50%;
		transform: translateX(-50%);
		width: 164px;
		text-align: center;
		font-size: 13px;
		line-height: 1.3;
		pointer-events: none;
	}
	.caption strong {
		display: block;
		font-weight: 600;
		overflow-wrap: anywhere;
	}
	.caption small {
		display: block;
		opacity: 0.65;
		font-size: 11px;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.port {
		max-width: 90px;
		overflow: hidden;
		text-overflow: ellipsis;
		position: absolute;
		left: calc(100% + 10px);
		white-space: nowrap;
		transform: translateY(-125%);
		font-size: 10px;
		opacity: 0.8;
	}
	.plus {
		position: absolute;
		left: calc(100% + 24px);
		transform: translateY(-50%);
		width: 24px;
		height: 24px;
		border: 1px solid #a9a4cf;
		border-radius: 6px;
		background: #fff;
		color: #6546ce;
		font: 500 18px/1 sans-serif;
	}
	.plus.labelled {
		left: calc(100% + 40px);
	}
	.plus::before {
		content: '';
		position: absolute;
		right: 100%;
		top: 50%;
		width: 18px;
		border-top: 2px solid #b9bccb;
	}
	.plus.labelled::before {
		width: 34px;
	}
	.tools {
		position: absolute;
		bottom: 100%;
		left: 50%;
		transform: translateX(-50%);
		display: flex;
		padding-bottom: 8px;
		opacity: 0;
		pointer-events: none;
	}
	.step:hover .tools,
	.step.selected .tools,
	.tools:focus-within {
		opacity: 1;
		pointer-events: auto;
	}
	.tools button {
		width: 26px;
		height: 26px;
		font-size: 13px;
		line-height: 1;
		border-radius: 6px;
	}
	.tools button:hover,
	.tools button:focus-visible,
	.plus:hover,
	.plus:focus-visible {
		background: #6546ce;
		color: #fff;
	}
</style>
