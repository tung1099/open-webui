<script lang="ts">
	import type { Snippet } from 'svelte';

	let {
		label,
		title = label,
		tone = 'neutral',
		pressed = undefined,
		disabled = false,
		onclick = undefined,
		children
	}: {
		label: string;
		title?: string;
		/** `active` marks a switch that is on, `danger` an action that ends something. */
		tone?: 'neutral' | 'active' | 'danger';
		pressed?: boolean;
		disabled?: boolean;
		onclick?: () => void;
		children: Snippet;
	} = $props();

	const tones = {
		neutral:
			'bg-base-100 text-base-900 group-hover:bg-base-200 dark:bg-base-800 dark:text-base-100 dark:group-hover:bg-base-700',
		active: 'bg-base-900 text-base-0 dark:bg-base-100 dark:text-base-900',
		danger: 'bg-red-600 text-white group-hover:bg-red-700'
	};
</script>

<button
	type="button"
	class="group flex w-26 min-w-0 cursor-pointer flex-col items-center gap-1.5 rounded-2xl outline-hidden disabled:cursor-default disabled:opacity-45"
	aria-pressed={pressed}
	{title}
	{disabled}
	{onclick}
>
	<span
		class="grid size-14 place-items-center rounded-full transition-colors duration-200 group-focus-visible:outline-2 group-focus-visible:outline-offset-2 group-focus-visible:outline-blue-500 motion-reduce:transition-none [&_svg]:size-6 {tones[
			tone
		]}"
	>
		{@render children()}
	</span>
	<span class="w-full truncate text-center text-xs text-base-600 dark:text-base-400">{label}</span>
</button>
