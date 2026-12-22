<script lang="ts">
	import { getAccessToken } from '$lib/stores/session';
	import { getOllamaVersion } from '$lib/apis/ollama';
	import { WEBUI_NAME } from '$lib/stores';
	import { onMount, getContext } from 'svelte';

	import BuildVersion from '$lib/components/common/BuildVersion.svelte';
	import UserSettingRow from './UserSettingRow.svelte';
	import UserSettingSection from './UserSettingSection.svelte';
	import SponsorNotice from '$lib/components/admin/Users/SponsorNotice.svelte';

	const i18n: any = getContext('i18n');

	let ollamaVersion = '';

	// $i18n.t('Emoji graphics provided by')
	// $i18n.t('licensed under')
	const licenses = [
		...APP_LICENSES,
		{
			name: 'Twemoji',
			version: '',
			license: 'CC-BY-4.0',
			url: 'https://github.com/jdecked/twemoji'
		},
		{ name: 'Inter', version: '', license: 'OFL-1.1', url: 'https://github.com/rsms/inter' },
		{
			name: 'Vazirmatn',
			version: '',
			license: 'OFL-1.1',
			url: 'https://github.com/rastikerdar/vazirmatn'
		}
	].sort((a, b) => a.name.replace('@', '').localeCompare(b.name.replace('@', '')));

	onMount(async () => {
		ollamaVersion = await getOllamaVersion(getAccessToken()).catch(() => '');
	});
</script>

<div id="tab-about" class="relative flex flex-col h-full justify-between text-sm">
	<div class="flex-1 min-h-0 overflow-y-auto scrollbar-hover pe-1.5">
		<UserSettingSection title={$i18n.t('settings.personal.about.title')} first>
			<UserSettingRow>
				<div slot="label" class="flex flex-col gap-1 text-xs text-base-800 dark:text-base-200">
					<div>{$WEBUI_NAME}</div>
					<div class="text-base-500 dark:text-base-400"><BuildVersion /></div>
				</div>
			</UserSettingRow>
		</UserSettingSection>

		{#if ollamaVersion}
			<UserSettingSection title={$i18n.t('settings.personal.about.sections.ollamaVersion.title')}>
				<div class="text-xs text-base-600 dark:text-base-400">{ollamaVersion}</div>
			</UserSettingSection>
		{/if}

		<UserSettingSection>
			<details class="text-xs text-base-400 dark:text-base-600">
				<summary
					class="w-fit cursor-pointer list-none hover:text-base-500 [&::-webkit-details-marker]:hidden"
				>
					{$i18n.t('Third-party notices')}
				</summary>
				<div class="mt-1 flex flex-wrap gap-x-2.5 gap-y-0.5 text-[10px]">
					{#each licenses as { name, version, license, url }}
						<a class="hover:text-base-500" href={url} target="_blank"
							>{name}{version ? ` ${version}` : ''}{license ? ` · ${license}` : ''}</a
						>
					{/each}
				</div>
				<a
					class="mt-2 block w-fit text-[10px] hover:text-base-500"
					href="https://github.com/open-webui/open-webui"
					target="_blank"
					>{$i18n.t('Full license texts ship with Open WebUI and alongside each package.')}</a
				>
			</details>

			<!-- LICENSE clauses 1 and 2: the copyright notice stays with every copy, whatever name it carries. -->
			<div class="text-xs text-base-500 dark:text-base-400">
				{$i18n.t('Based on')} Open WebUI · {$i18n.t('Copyright (c)')} 2023- Open WebUI Inc.
				<a
					href="https://github.com/open-webui/open-webui/blob/main/LICENSE"
					target="_blank"
					class="underline">{$i18n.t('All rights reserved.')}</a
				>
			</div>
		</UserSettingSection>

		<SponsorNotice />
	</div>
</div>
