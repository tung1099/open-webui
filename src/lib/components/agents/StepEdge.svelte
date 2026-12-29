<script lang="ts">
	import {
		BaseEdge,
		EdgeLabelRenderer,
		getBezierPath,
		getSmoothStepPath,
		type EdgeProps
	} from '@xyflow/svelte';
	import { getContext } from 'svelte';
	import type { Canvas } from './canvas';
	type $$Props = EdgeProps;
	export let id: EdgeProps['id'];
	export let source: EdgeProps['source'];
	export let target: EdgeProps['target'];
	export let sourceX: EdgeProps['sourceX'];
	export let sourceY: EdgeProps['sourceY'];
	export let sourcePosition: EdgeProps['sourcePosition'];
	export let targetX: EdgeProps['targetX'];
	export let targetY: EdgeProps['targetY'];
	export let targetPosition: EdgeProps['targetPosition'];
	export let markerEnd: EdgeProps['markerEnd'] = undefined;
	export let selected: EdgeProps['selected'] = false;
	export let sourceHandleId: EdgeProps['sourceHandleId'] = undefined;
	$$restProps;
	const canvas = getContext<Canvas>('canvas');
	const { readonly, runs, counts } = canvas;
	// An edge that leads back, as from the last step of a loop, passes below the steps.
	$: [path, x, y] =
		targetX < sourceX
			? getSmoothStepPath({
					sourceX,
					sourceY,
					sourcePosition,
					targetX,
					targetY,
					targetPosition,
					centerY: Math.max(sourceY, targetY) + 105,
					borderRadius: 14
				})
			: getBezierPath({ sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition });
	$: from = $runs.get(source);
	$: count = $counts.get(source + ':' + (sourceHandleId ?? 'main')) ?? 0;
	// The built-in templates report no items by port.
	$: used = $runs.has(target) && (count > 0 || (!!from && !from.result));
</script>

<BaseEdge
	{id}
	{path}
	{markerEnd}
	style="stroke-width:2;stroke:{selected ? '#8363e6' : used ? '#10b981' : '#a3a6b8'}"
/>
{#if used && count}
	<EdgeLabelRenderer>
		<small style="transform:translate(-50%,-100%) translate({x}px,{y - 12}px)">{count} mục</small>
	</EdgeLabelRenderer>
{/if}
{#if !$readonly}
	<EdgeLabelRenderer>
		<div class="nodrag nopan" style="transform:translate(-50%,-50%) translate({x}px,{y}px)">
			<button
				title="Chèn node"
				aria-label="Chèn node vào đường nối"
				on:click|stopPropagation={() =>
					canvas.add({ id: source, handle: sourceHandleId, edge: id })}>+</button
			>
			<button
				title="Gỡ kết nối"
				aria-label="Gỡ kết nối"
				on:click|stopPropagation={() => canvas.unlink(id)}>✕</button
			>
		</div>
	</EdgeLabelRenderer>
{/if}

<style>
	small {
		position: absolute;
		font-size: 10px;
		color: #0b9867;
		pointer-events: none;
	}
	div {
		position: absolute;
		padding: 8px;
		pointer-events: all;
		opacity: 0.35;
	}
	div:hover,
	div:focus-within {
		opacity: 1;
	}
	button {
		display: block;
		width: 20px;
		height: 20px;
		border: 1px solid #a9a4cf;
		border-radius: 5px;
		background: #fff;
		color: #6546ce;
		font: 600 13px/1 sans-serif;
	}
	:global(.dark) button {
		background: #25262f;
		border-color: #6b66a0;
		color: #c3b5ff;
	}
	:global(.dark) small {
		color: #34d399;
	}
	/* Beside the plus, which stays under the pointer. */
	button + button {
		position: absolute;
		left: 31px;
		top: 8px;
		visibility: hidden;
	}
	div:hover button + button,
	div:focus-within button + button {
		visibility: visible;
	}
	button:hover,
	button:focus-visible,
	:global(.dark) button:hover,
	:global(.dark) button:focus-visible {
		background: #6546ce;
		color: #fff;
	}
</style>
