<script lang="ts">
	import { createEventDispatcher, getContext, onMount } from 'svelte';
	import { getVoices } from '$lib/apis/audio';
	import { config, settings } from '$lib/stores';
	import { getAccessToken } from '$lib/stores/session';
	import Dropdown from '$lib/components/common/Dropdown.svelte';
	import DropdownMenu from '$lib/components/common/DropdownMenu.svelte';
	import Switch from '$lib/components/common/Switch.svelte';
	import Check from '$lib/components/icons/Check.svelte';
	import ChevronDown from '$lib/components/icons/ChevronDown.svelte';
	import SoundHigh from '$lib/components/icons/SoundHigh.svelte';

	const i18n = getContext<any>('i18n');
	const dispatch = createEventDispatcher<{ voice: string; interruption: boolean }>();

	export let voice = '';
	/** The model brings its own voice, which nobody can change here. */
	export let fixed = false;
	export let interruption = false;

	let show = false;
	let voices: { id: string; name: string }[] = [];

	$: current = voices.find(({ id }) => id === voice)?.name ?? voice;
	// "Trúc Ly (Nữ, miền Bắc)" is too long for the button.
	$: shortName = current.replace(/\s*\(.*\)$/, '');

	const showSelected = (list: HTMLElement) => {
		// The menu has no size yet while it is being put in place.
		requestAnimationFrame(() => {
			const selected = list.querySelector<HTMLElement>('[aria-checked="true"]');
			if (selected)
				list.scrollTop = selected.offsetTop - (list.clientHeight - selected.clientHeight) / 2;
		});
	};

	onMount(() => {
		if ($settings?.audio?.tts?.engine === 'browser-kokoro') return;
		if ($config?.audio?.tts?.engine) {
			getVoices(getAccessToken())
				.then((res) => (voices = res?.voices ?? []))
				.catch((error) => console.error(error));
			return;
		}
		const readVoices = () => {
			const language = $i18n.language.split('-')[0];
			const all = speechSynthesis.getVoices();
			const own = all.filter(({ lang }) => lang.startsWith(language));
			voices = (own.length ? own : all).map(({ voiceURI, name }) => ({ id: voiceURI, name }));
		};
		readVoices();
		speechSynthesis.addEventListener('voiceschanged', readVoices);
		return () => speechSynthesis.removeEventListener('voiceschanged', readVoices);
	});
</script>

<Dropdown bind:show align="end" role="dialog" ariaLabel={$i18n.t('Voice settings')}>
	<button
		type="button"
		class="flex min-h-11 max-w-56 cursor-pointer items-center gap-2 rounded-full px-3.5 text-sm text-base-700 transition-colors duration-150 hover:bg-base-100 focus-visible:outline-2 focus-visible:outline-blue-500 dark:text-base-300 dark:hover:bg-base-800"
		aria-label={shortName
			? $i18n.t('Voice: {{name}}', { name: shortName })
			: $i18n.t('Voice settings')}
	>
		<SoundHigh className="size-4 shrink-0" />
		<span class="truncate">{fixed || !shortName ? $i18n.t('Voice') : shortName}</span>
		<ChevronDown className="size-3 shrink-0" strokeWidth="2.5" />
	</button>

	<div slot="content">
		<DropdownMenu className="w-72 max-w-[calc(100vw-1.5rem)] z-[9999]">
			{#if fixed}
				<p class="px-3 py-2 text-sm text-base-600 dark:text-base-400">
					{$i18n.t('This model has its own voice.')}
				</p>
			{:else if voices.length}
				<div
					use:showSelected
					class="relative max-h-72 overflow-y-auto"
					role="radiogroup"
					aria-label={$i18n.t('Voice')}
				>
					{#each voices as { id, name } (id)}
						<button
							type="button"
							role="radio"
							aria-checked={id === voice}
							class="flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 rounded-xl px-3 text-start text-sm transition-colors duration-150 hover:bg-base-100/70 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-blue-500 dark:hover:bg-base-800/70"
							on:click={() => dispatch('voice', id)}
						>
							<span class="truncate">{name}</span>
							{#if id === voice}<Check className="size-4 shrink-0" strokeWidth="2.5" />{/if}
						</button>
					{/each}
				</div>
			{/if}
			<div
				class="flex min-h-11 items-center justify-between gap-3 px-3 py-2 {fixed || voices.length
					? 'mt-1 border-t border-base-100 dark:border-base-800'
					: ''}"
			>
				<div>
					<p id="voice-interruption" class="text-sm">{$i18n.t('Interrupt by speaking')}</p>
					<p class="text-xs text-base-500">
						{$i18n.t('Works best with headphones.')}
					</p>
				</div>
				<Switch
					ariaLabelledbyId="voice-interruption"
					state={interruption}
					on:change={({ detail }) => dispatch('interruption', detail)}
				/>
			</div>
		</DropdownMenu>
	</div>
</Dropdown>
