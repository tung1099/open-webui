<script lang="ts">
	import { getContext } from 'svelte';
	import { getAccessToken } from '$lib/stores/session';
	import { getHubSkill, type HubSkill, type HubSkillDetail } from '$lib/apis/skillhub';
	import { formatFileSize } from '$lib/utils';
	import Modal from '$lib/components/common/Modal.svelte';
	import Spinner from '$lib/components/common/Spinner.svelte';
	import ArrowUpRight from '$lib/components/icons/ArrowUpRight.svelte';
	import XMark from '$lib/components/icons/XMark.svelte';

	const i18n = getContext<typeof import('$lib/i18n').default>('i18n');

	export let show = false;
	export let skill: HubSkill;
	export let url: string;
	export let canInstall: boolean;
	export let installing: boolean;
	export let onInstall: (skill: HubSkill) => void;

	let detail: HubSkillDetail | null = null;
	let error = '';
	let request = 0;

	const load = async (target: HubSkill) => {
		const current = ++request;
		detail = null;
		error = '';
		try {
			const result = await getHubSkill(getAccessToken(), target);
			if (current === request) detail = result;
		} catch (err) {
			if (current === request) error = String(err);
		}
	};
	$: if (show) void load(skill);
</script>

<Modal
	ariaLabel={skill.name}
	bind:show
	size="md"
	className="rounded-2xl bg-base-0 dark:bg-base-900"
>
	<div class="flex max-h-[calc(100dvh-3rem)] flex-col text-base-900 dark:text-base-100">
		<div class="flex shrink-0 items-start gap-3 px-5 pt-4 pb-2">
			<div class="min-w-0 flex-1">
				<h2 dir="auto" class="text-base font-medium break-words">{skill.name}</h2>
				<p class="mt-0.5 text-xs break-words text-base-500 dark:text-base-400">
					{[skill.namespace, detail?.owner, detail?.version ?? skill.version]
						.filter(Boolean)
						.join(' · ')}
				</p>
			</div>
			<button
				type="button"
				class="rounded-lg p-1 text-base-500 transition hover:text-base-700 dark:text-base-400 dark:hover:text-base-200"
				aria-label={$i18n.t('Close')}
				on:click={() => (show = false)}
			>
				<XMark className="size-4" />
			</button>
		</div>

		<div class="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain px-5 pb-4">
			<p dir="auto" class="text-[0.8125rem] leading-5 text-base-700 dark:text-base-300">
				{skill.description}
			</p>
			{#if error}
				<p class="text-xs text-red-600 dark:text-red-400" role="alert">{error}</p>
			{:else if !detail}
				<div class="flex justify-center py-8"><Spinner className="size-4" /></div>
			{:else}
				{#if detail.files.length}
					<section>
						<h3 class="mb-1 text-xs text-base-500 dark:text-base-400">{$i18n.t('Files')}</h3>
						<ul class="max-h-32 overflow-y-auto font-mono text-xs leading-5">
							{#each detail.files as file (file.path)}
								<li class="flex gap-3">
									<span class="min-w-0 flex-1 truncate">{file.path}</span>
									<span class="shrink-0 text-base-500 dark:text-base-400"
										>{file.size === null ? '' : formatFileSize(file.size)}</span
									>
								</li>
							{/each}
						</ul>
					</section>
				{/if}
				{#if detail.content}
					<section>
						<h3 class="mb-1 text-xs text-base-500 dark:text-base-400">SKILL.md</h3>
						<!-- Plain text on purpose: a stranger's file, shown exactly as the model will read it. -->
						<pre
							dir="auto"
							class="rounded-xl bg-base-50 p-3 font-mono text-xs leading-5 break-words whitespace-pre-wrap dark:bg-base-850">{detail.content}</pre>
					</section>
				{/if}
			{/if}
		</div>

		<div
			class="flex shrink-0 flex-wrap items-center justify-end gap-x-3 gap-y-2 border-t border-base-100 px-5 py-3 dark:border-base-850"
		>
			<p class="min-w-48 flex-1 text-xs leading-4 text-base-500 dark:text-base-400">
				{$i18n.t('Skills can contain instructions and scripts. Read them before installing.')}
			</p>
			<a
				href="{url}/space/{encodeURIComponent(skill.namespace)}/{encodeURIComponent(skill.slug)}"
				target="_blank"
				rel="noopener noreferrer"
				class="flex items-center gap-1 text-xs text-base-600 hover:text-base-900 dark:text-base-300 dark:hover:text-base-0"
			>
				{$i18n.t('View on SkillHub')}
				<ArrowUpRight className="size-3" />
			</a>
			{#if canInstall}
				<button
					type="button"
					class="flex h-9 items-center gap-2 rounded-full bg-base-900 px-4 text-sm font-medium text-base-0 transition hover:bg-base-800 disabled:opacity-60 dark:bg-base-0 dark:text-base-900 dark:hover:bg-base-100"
					disabled={installing || !detail}
					on:click={() => detail && onInstall(detail)}
				>
					{#if installing}<Spinner className="size-3.5" />{/if}
					{$i18n.t('Install skill')}
				</button>
			{/if}
		</div>
	</div>
</Modal>
