<script lang="ts">
	import { getAccessToken, clearAccessToken } from '$lib/stores/session';

	import { getBackendConfig, getVersionUpdates } from '$lib/apis';
	import { getAdminConfig, updateAdminConfig } from '$lib/apis/auths';
	import BuildVersion from '$lib/components/common/BuildVersion.svelte';
	import { WEBUI_BUILD_CHANNEL, WEBUI_VERSION } from '$lib/constants';
	import { config } from '$lib/stores';
	import { compareVersion, getChangedKeys } from '$lib/utils';
	import { onMount, getContext, tick } from 'svelte';
	import { toast } from 'svelte-sonner';
	import Events from './Events.svelte';
	import AdminSettingField from './AdminSettingField.svelte';
	import AdminSettingSection from './AdminSettingSection.svelte';
	import AdminSettingSaveButton from './AdminSettingSaveButton.svelte';

	const i18n: any = getContext('i18n');

	export let saveHandler: Function;

	let updateAvailable: boolean | null = null;
	let version = {
		current: WEBUI_VERSION,
		latest: ''
	};

	let adminConfig: any = null;
	let saving = false;

	let savedConfig: Record<string, any> | null = null;

	export let dirty = false;
	$: dirty = getChangedKeys(savedConfig, settings).length > 0;
	$: settings = { WEBUI_URL: adminConfig?.WEBUI_URL };
	$: settingLabels = {
		WEBUI_URL: $i18n.t('settings.admin.general.webuiUrl.label')
	};
	const inputClass =
		'w-full h-7 rounded-lg border border-base-100/50 bg-base-50/40 px-2 text-xs text-base-700 outline-hidden transition-colors placeholder:text-base-300 focus:border-blue-400 dark:border-base-0/[0.04] dark:bg-base-0/[0.03] dark:text-base-300 dark:placeholder:text-base-700 dark:focus:border-blue-500';
	const checkForVersionUpdates = async () => {
		updateAvailable = null;
		version = await getVersionUpdates(getAccessToken()).catch((error) => {
			return {
				current: WEBUI_VERSION,
				latest: null
			};
		});

		console.info(version);

		updateAvailable = compareVersion(version.latest, version.current);
		console.info(updateAvailable);
	};

	const updateHandler = async () => {
		if (saving) return;
		saving = true;
		try {
			const res = await updateAdminConfig(getAccessToken(), adminConfig);
			if (!res) throw new Error($i18n.t('Failed to update settings'));
			if (res.sessions_revoked) {
				clearAccessToken();
				window.location.href = '/auth?state=logout&form=signin';
				return;
			}
			savedConfig = structuredClone(settings);
			await config.set(await getBackendConfig());
			saveHandler();
		} catch (error) {
			toast.error(
				error instanceof Error
					? error.message
					: Array.isArray(error)
						? error.map((entry) => entry.msg).join('\n')
						: String(error)
			);
		} finally {
			saving = false;
		}
	};

	onMount(async () => {
		adminConfig = await getAdminConfig(getAccessToken());

		await tick();
		savedConfig = structuredClone(settings);

		if (WEBUI_BUILD_CHANNEL === 'main' && $config?.features?.enable_version_update_check) {
			checkForVersionUpdates();
		}
	});
</script>

<form
	class="flex h-full flex-col justify-between text-sm"
	on:submit|preventDefault={async () => {
		updateHandler();
	}}
>
	<div class="flex-1 min-h-0 overflow-y-auto scrollbar-hover pe-1.5">
		{#if adminConfig !== null}
			<AdminSettingSection title={$i18n.t('settings.admin.general.title')} first>
				<div class="flex items-start justify-between gap-4">
					<div class="min-w-0 text-xs">
						<div class="text-base-800 dark:text-base-200">
							{$i18n.t('settings.admin.general.version.label')}
						</div>
						<div class="mt-1 flex flex-wrap gap-x-1 text-base-700 dark:text-base-200">
							<BuildVersion />

							{#if WEBUI_BUILD_CHANNEL === 'main' && $config?.features?.enable_version_update_check}
								{#if version.latest === null}
									<span class="text-base-500 dark:text-base-400"
										>{$i18n.t('Could not check for updates')}</span
									>
								{:else}
									<a
										href="https://github.com/open-webui/open-webui/releases/tag/v{version.latest}"
										target="_blank"
										class="text-base-500 hover:text-base-700 dark:text-base-500 dark:hover:text-base-300"
									>
										{updateAvailable === null
											? $i18n.t('Checking for updates...')
											: updateAvailable
												? `(v${version.latest} ${$i18n.t('available!')})`
												: $i18n.t('(latest)')}
									</a>
								{/if}
							{/if}
						</div>
					</div>

					{#if WEBUI_BUILD_CHANNEL === 'main' && $config?.features?.enable_version_update_check}
						<button
							class="shrink-0 text-xs text-base-500 transition-colors hover:text-base-900 dark:text-base-500 dark:hover:text-base-0"
							type="button"
							on:click={() => {
								checkForVersionUpdates();
							}}
						>
							{$i18n.t('settings.admin.general.checkForUpdates.label')}
						</button>
					{/if}
				</div>

				<AdminSettingField
					label={$i18n.t('settings.admin.general.webuiUrl.label')}
					description={$i18n.t('settings.admin.general.webuiUrl.description')}
					forId="webui-url"
				>
					<input
						id="webui-url"
						class={inputClass}
						type="text"
						placeholder={`e.g.) "http://localhost:3000"`}
						bind:value={adminConfig.WEBUI_URL}
					/>
				</AdminSettingField>
			</AdminSettingSection>

			<Events />
		{/if}
	</div>

	<div class="flex justify-end pt-3 text-sm font-normal">
		<AdminSettingSaveButton {settings} {savedConfig} labels={settingLabels} disabled={saving} />
	</div>
</form>
