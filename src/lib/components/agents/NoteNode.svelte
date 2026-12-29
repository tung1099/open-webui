<script lang="ts">
	import type { NodeProps } from '@xyflow/svelte';
	import { getContext } from 'svelte';
	import type { Canvas } from './canvas';
	import type { Step } from './workflow';
	type $$Props = NodeProps;
	export let data: NodeProps['data'];
	export let id: string;
	$$restProps;
	const canvas = getContext<Canvas>('canvas');
	const { readonly, focus } = canvas;
	$: note = data as Step;
	let box: HTMLTextAreaElement;
	const resized = () => {
		const { offsetWidth: width, offsetHeight: height } = box;
		if (width !== note.width || height !== note.height) canvas.update(id, { width, height });
	};
</script>

<div class="note" class:selected={$focus === id}>
	<div class="grip">
		<span>✐ Ghi chú</span>
		{#if !$readonly}<button
				class="nodrag"
				aria-label="Xóa ghi chú"
				on:click|stopPropagation={() => canvas.remove(id)}>✕</button
			>{/if}
	</div>
	<textarea
		bind:this={box}
		class="nodrag nowheel"
		aria-label="Nội dung ghi chú"
		placeholder="Ghi chú cho luồng…"
		readonly={$readonly}
		value={note.value ?? ''}
		style="width:{note.width ?? 220}px;height:{note.height ?? 100}px"
		on:input={(e) => canvas.update(id, { value: e.currentTarget.value })}
		on:pointerup={resized}
	></textarea>
</div>

<style>
	.note {
		border: 1px solid #d9b64a;
		border-radius: 10px;
		background: #fff6d6;
		color: #54430d;
	}
	:global(.dark) .note {
		background: #3a3421;
		color: #f4e6b8;
		border-color: #7d6a30;
	}
	.selected {
		box-shadow: 0 0 0 4px #d9b64a55;
	}
	.grip {
		display: flex;
		justify-content: space-between;
		padding: 4px 8px;
		font-size: 11px;
		cursor: grab;
	}
	button {
		padding: 0 4px;
	}
	textarea {
		display: block;
		min-width: 140px;
		min-height: 50px;
		padding: 4px 10px 10px;
		border: 0;
		outline: 0;
		background: transparent;
		font-size: 13px;
		line-height: 1.5;
		resize: both;
	}
</style>
