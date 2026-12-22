<script>
	import { getContext } from 'svelte';
	import { WEBUI_NAME } from '$lib/stores';
	const i18n = getContext('i18n');

	export let show = true;
	export let getStartedHandler = () => {};
</script>

{#if show}
	<div
		class="relative flex h-dvh w-full flex-col items-center justify-center gap-6 bg-base-0 px-6 text-center text-base-900 dark:bg-base-1000 dark:text-base-100"
	>
		<img
			id="logo"
			crossorigin="anonymous"
			src="/static/favicon.png"
			class="size-16 rounded-full"
			alt=""
		/>
		<h1 class="m-0 text-3xl font-medium tracking-tight text-balance">{$WEBUI_NAME}</h1>
		<button
			type="button"
			class="h-10 rounded-xl bg-base-900 px-6 text-sm font-medium text-base-0 transition hover:bg-base-1000 dark:bg-base-100 dark:text-base-900 dark:hover:bg-base-0"
			on:click={() => getStartedHandler()}
		>
			{$i18n.t('Get started')}
		</button>
	</div>
{/if}
