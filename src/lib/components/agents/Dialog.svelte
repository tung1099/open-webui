<script lang="ts">
	import { onMount } from 'svelte';
	export let title: string;
	export let close: () => void;
	let dialog: HTMLDialogElement;
	onMount(() => dialog.showModal());
</script>

<dialog
	bind:this={dialog}
	aria-label={title}
	on:cancel|preventDefault={close}
	on:click={(e) => e.target === dialog && close()}
>
	<header>
		<strong>{title}</strong><button aria-label="Đóng" on:click={close}>✕</button>
	</header>
	<slot />
</dialog>

<style>
	dialog {
		margin: auto;
		width: min(480px, 94vw);
		max-height: 88vh;
		overflow: auto;
		padding: 18px;
		border-radius: 14px;
		background: #fff;
		color: #24243a;
		font-size: 14px;
	}
	:global(.dark) dialog {
		background: #1d1e26;
		color: #ececf4;
	}
	:global(.dark) dialog :global(option) {
		background: #25262f;
	}
	dialog::backdrop {
		background: #0b0b1499;
	}
	dialog :global(:is(header, footer, li)) {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	dialog :global(:is(header strong, li span)) {
		flex: 1;
		min-width: 0;
		overflow-wrap: anywhere;
	}
	dialog :global(footer) {
		justify-content: flex-end;
	}
	dialog :global(form) {
		display: grid;
		gap: 12px;
	}
	dialog :global(label) {
		display: grid;
		gap: 5px;
		font-weight: 600;
		font-size: 13px;
	}
	dialog :global(:is(input, select)) {
		min-width: 0;
		padding: 8px 10px;
		border: 1px solid #8886;
		border-radius: 8px;
		background: transparent;
		font-weight: 400;
	}
	dialog :global(:is(p, small)) {
		opacity: 0.75;
		line-height: 1.5;
		margin: 8px 0;
	}
	dialog :global(small) {
		display: block;
		margin: 0;
	}
	dialog :global(li) {
		padding: 8px 0;
		border-bottom: 1px solid #8883;
	}
	dialog :global(ul) {
		margin-bottom: 14px;
	}
	dialog :global(button) {
		padding: 7px 12px;
		border-radius: 8px;
		background: #8461ed20;
	}
	dialog :global(.primary) {
		background: #6546ce;
		color: #fff;
	}
	dialog :global(.error) {
		color: #d75249;
		opacity: 1;
	}
</style>
