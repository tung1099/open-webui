<script lang="ts">
	import { getContext, onMount, setContext } from 'svelte';
	import { writable } from 'svelte/store';
	import { getAccessToken } from '$lib/stores/session';
	import { WEBUI_NAME, mobile, showSidebar, user } from '$lib/stores';
	import type { WorkspaceContext } from '$lib/types';
	import { getPageContext } from '$lib/utils/page';
	import { getSkillHub } from '$lib/apis/skillhub';
	import PageTitle from '$lib/components/common/PageTitle.svelte';
	import Spinner from '$lib/components/common/Spinner.svelte';
	import ArrowUpRight from '$lib/components/icons/ArrowUpRight.svelte';
	import Sidebar from '$lib/components/icons/Sidebar.svelte';
	import Skills from '$lib/components/workspace/Skills.svelte';
	import DiscoverSkills from './DiscoverSkills.svelte';

	const i18n = getContext<typeof import('$lib/i18n').default>('i18n');
	const { goto, tab: pageTab } = getPageContext();

	// The workspace's skill list reports its count through this.
	setContext<WorkspaceContext>('workspace', {
		workspaceCounts: writable({
			models: null,
			knowledge: null,
			prompts: null,
			skills: null,
			tools: null
		})
	});

	let tab: 'mine' | 'discover' = 'mine';
	let hub: { enabled: boolean; url: string | null } | null = null;
	let error = '';

	const allowed = $user?.role === 'admin' || !!$user?.permissions?.workspace?.skills;

	const load = async () => {
		error = '';
		try {
			hub = await getSkillHub(getAccessToken());
		} catch (err) {
			error = String(err);
		}
	};

	onMount(() => {
		if (allowed) void load();
		else void goto('/', { replaceState: true });
	});
</script>

{#if allowed}
	<div
		class="flex h-full max-h-full w-full min-w-0 max-w-full flex-1 flex-col {$showSidebar &&
		!pageTab
			? 'md:max-w-[calc(100%-var(--sidebar-width))]'
			: ''}"
	>
		<div class="flex shrink-0 items-center gap-2 px-1.5 pt-1 pb-1.5 md:px-2.5">
			{#if $mobile && !pageTab && !$showSidebar}
				<button
					type="button"
					class="rounded-lg p-1.5 transition hover:bg-base-100 dark:hover:bg-base-850"
					aria-label={$i18n.t('Open Sidebar')}
					on:click={() => showSidebar.set(true)}
				>
					<Sidebar className="size-4" />
				</button>
			{/if}
			<div
				role="tablist"
				aria-label={$i18n.t('Skill Hub')}
				class="flex min-w-0 flex-1 items-center gap-0.5 md:gap-1"
			>
				{#each [['mine', $i18n.t('My skills')], ['discover', $i18n.t('Discover')]] as const as [value, label]}
					<button
						type="button"
						role="tab"
						aria-selected={tab === value}
						class="inline-flex min-w-fit items-center px-1 text-sm transition {tab === value
							? 'text-base-900 dark:text-base-100'
							: 'text-base-500 hover:text-base-700 dark:text-base-400 dark:hover:text-base-0'}"
						on:click={() => (tab = value)}>{label}</button
					>
				{/each}
			</div>
			{#if hub?.url}
				<a
					href={hub.url}
					target="_blank"
					rel="noopener noreferrer"
					class="flex shrink-0 items-center gap-1 px-1 text-xs text-base-500 transition hover:text-base-800 dark:text-base-400 dark:hover:text-base-100"
				>
					{$i18n.t('Open SkillHub')}
					<ArrowUpRight className="size-3" />
				</a>
			{/if}
		</div>

		<div class="min-h-0 flex-1 overflow-x-hidden overflow-y-auto px-3 pb-3">
			{#if tab === 'mine'}
				<Skills community={false} />
			{:else if hub?.enabled}
				<DiscoverSkills url={hub.url ?? ''} />
			{:else if hub || error}
				<div class="mx-auto max-w-sm py-16 text-center">
					<div class="mb-1.5 text-sm">
						{hub ? $i18n.t('SkillHub is not connected') : error}
					</div>
					{#if hub}
						<p class="text-xs leading-5 text-base-500 dark:text-base-400">
							{$i18n.t('Set SKILLHUB_URL to the address of your SkillHub and restart the app.')}
						</p>
					{:else}
						<button
							type="button"
							class="mt-2 rounded-lg px-2.5 py-1.5 text-xs transition hover:bg-base-100 dark:hover:bg-base-800"
							on:click={load}>{$i18n.t('Retry')}</button
						>
					{/if}
				</div>
			{:else}
				<div class="flex justify-center py-16"><Spinner className="size-5" /></div>
			{/if}
		</div>
	</div>

	<!-- After the skill list, which names the page "Skills". -->
	{#key tab}
		<PageTitle title={`${$i18n.t('Skill Hub')} / ${$WEBUI_NAME}`} />
	{/key}
{/if}
