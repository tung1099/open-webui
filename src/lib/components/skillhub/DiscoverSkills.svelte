<script lang="ts">
	import { getContext, onDestroy, onMount } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { getAccessToken } from '$lib/stores/session';
	import { skills as _skills, user } from '$lib/stores';
	import { getSkills } from '$lib/apis/skills';
	import { downloadHubSkill, searchHubSkills, type HubSkill } from '$lib/apis/skillhub';
	import { formatNumber } from '$lib/utils';
	import NativeSelect from '$lib/components/common/NativeSelect.svelte';
	import Pagination from '$lib/components/common/Pagination.svelte';
	import Spinner from '$lib/components/common/Spinner.svelte';
	import Check from '$lib/components/icons/Check.svelte';
	import Download from '$lib/components/icons/Download.svelte';
	import Search from '$lib/components/icons/Search.svelte';
	import Star from '$lib/components/icons/Star.svelte';
	import SkillImport from '$lib/components/workspace/Skills/SkillImport.svelte';
	import HubSkillModal from './HubSkillModal.svelte';

	const i18n = getContext<typeof import('$lib/i18n').default>('i18n');

	export let url: string;

	let query = '';
	let sort = 'popular';
	let page = 1;
	let items: HubSkill[] | null = null;
	let total = 0;
	let perPage = 24;
	let error = '';
	let loading = false;
	let request = 0;
	let timer: ReturnType<typeof setTimeout>;

	let selected: HubSkill | null = null;
	let showDetail = false;
	let installing = false;
	let showImport = false;
	let importFiles: File[] = [];
	// By ID only: the registry has unrelated skills of the same name in other namespaces.
	let ownIds = new Set<string>();

	$: canInstall =
		$user?.role === 'admin' ||
		(!!$user?.permissions?.workspace?.skills_import && !!$user?.permissions?.workspace?.skills);

	const load = async () => {
		const current = ++request;
		loading = true;
		error = '';
		const q = query.trim();
		try {
			const result = await searchHubSkills(getAccessToken(), {
				q,
				sort: sort === 'newest' ? 'newest' : q ? 'relevance' : 'downloads',
				page
			});
			if (current !== request) return;
			items = result.items;
			total = result.total;
			perPage = result.per_page;
		} catch (err) {
			if (current === request) error = String(err);
		} finally {
			if (current === request) loading = false;
		}
	};
	const search = () => {
		clearTimeout(timer);
		page = 1;
		void load();
	};
	const loadOwn = async () => {
		const list = await getSkills(getAccessToken()).catch(() => null);
		if (!list) return;
		_skills.set(list);
		ownIds = new Set(list.map(({ id }: { id: string }) => id));
	};

	let shownPage = page;
	$: if (page !== shownPage) {
		shownPage = page;
		void load();
	}

	const install = async (skill: HubSkill) => {
		if (installing) return;
		installing = true;
		try {
			importFiles = [await downloadHubSkill(getAccessToken(), skill)];
			showDetail = false;
			showImport = true;
		} catch (err) {
			toast.error(String(err));
		} finally {
			installing = false;
		}
	};

	onMount(() => {
		void load();
		void loadOwn();
	});
	onDestroy(() => {
		clearTimeout(timer);
		request++;
	});
</script>

<SkillImport
	bind:show={showImport}
	files={importFiles}
	onImported={async () => {
		toast.success($i18n.t('Skill imported successfully'));
		await loadOwn();
	}}
/>
{#if selected}
	<HubSkillModal
		bind:show={showDetail}
		skill={selected}
		{url}
		{canInstall}
		{installing}
		onInstall={install}
	/>
{/if}

<div class="flex h-8 w-full items-center gap-2 pb-1">
	<label class="flex h-full min-w-0 flex-1 items-center gap-2 px-1 text-base-500">
		<Search className="size-3.5 shrink-0" />
		<input
			class="min-w-0 flex-1 bg-transparent text-[0.8125rem] text-base-800 outline-hidden placeholder:text-base-500 dark:text-base-100"
			bind:value={query}
			maxlength="200"
			on:input={() => {
				clearTimeout(timer);
				timer = setTimeout(search, 400);
			}}
			on:keydown={(event) => {
				if (event.key === 'Enter' && !event.isComposing) search();
			}}
			aria-label={$i18n.t('Search SkillHub')}
			placeholder={$i18n.t('Search SkillHub')}
		/>
	</label>
	{#if loading && items}<Spinner className="size-3.5" />{/if}
	<label>
		<span class="sr-only">{$i18n.t('Sort')}</span>
		<NativeSelect
			className="cursor-pointer rounded-lg bg-transparent py-1 ps-2 pe-7 text-xs text-base-600 outline-hidden dark:bg-base-900 dark:text-base-300"
			bind:value={sort}
			options={[
				{ value: 'popular', label: $i18n.t('Popular') },
				{ value: 'newest', label: $i18n.t('Newest') }
			]}
			on:change={search}
		/>
	</label>
</div>

{#if error}
	<div class="py-16 text-center">
		<p class="text-sm" role="alert">{error}</p>
		<button
			type="button"
			class="mt-3 rounded-lg px-2.5 py-1.5 text-xs transition hover:bg-base-100 dark:hover:bg-base-800"
			on:click={load}>{$i18n.t('Retry')}</button
		>
	</div>
{:else if !items}
	<div class="flex justify-center py-16"><Spinner className="size-5" /></div>
{:else if !items.length}
	<p class="py-16 text-center text-sm" role="status">{$i18n.t('No skills found')}</p>
{:else}
	<div class="@container pt-1" aria-busy={loading}>
		<ul class="grid grid-cols-1 gap-2 @xl:grid-cols-2 @4xl:grid-cols-3">
			{#each items as skill (`${skill.namespace}/${skill.slug}`)}
				<li class="min-w-0">
					<button
						type="button"
						class="flex h-full w-full flex-col rounded-2xl border border-base-100 px-4 py-3 text-start transition hover:bg-base-50 dark:border-base-800 dark:hover:bg-base-850"
						on:click={() => {
							selected = skill;
							showDetail = true;
						}}
					>
						<span class="flex w-full items-center gap-2">
							<span dir="auto" class="min-w-0 flex-1 truncate text-sm font-medium"
								>{skill.name}</span
							>
							{#if ownIds.has(skill.slug)}
								<span
									class="flex shrink-0 items-center gap-1 text-xs text-base-600 dark:text-base-300"
								>
									<Check className="size-3" />{$i18n.t('Same name as one of yours')}
								</span>
							{/if}
						</span>
						<span
							dir="auto"
							class="mt-1 line-clamp-2 min-h-8 text-xs leading-4 text-base-600 dark:text-base-400"
							>{skill.description}</span
						>
						<span
							class="mt-2.5 flex w-full items-center gap-3 text-xs tabular-nums text-base-500 dark:text-base-400"
						>
							<span class="min-w-0 flex-1 truncate">{skill.namespace}</span>
							<span class="flex items-center gap-1">
								<Download className="size-3" />
								<span class="sr-only">{$i18n.t('Downloads')}</span>{formatNumber(skill.downloads)}
							</span>
							<span class="flex items-center gap-1">
								<Star className="size-3" />
								<span class="sr-only">{$i18n.t('Stars')}</span>{formatNumber(skill.stars)}
							</span>
						</span>
					</button>
				</li>
			{/each}
		</ul>
	</div>
	{#if total > perPage}
		<div class="mt-4 mb-2 flex justify-center">
			<Pagination bind:page count={total} {perPage} />
		</div>
	{/if}
{/if}
